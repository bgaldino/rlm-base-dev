#!/usr/bin/env python3
"""Offline tests for the Context Service DocGen tooling.

Covers ``skills/context-service/scripts/link_transformation.py`` and the
Context Service behavior of ``docgen_template_manage.py`` of the document-generation skill: file-link repair,
``update --reactivate`` and create-time validation. No org is touched.

    python tests/skills/document-generation/test_docgen_context_tooling.py
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "skills", "context-service", "scripts"))
sys.path.insert(0, os.path.join(REPO_ROOT, "skills", "document-generation", "scripts"))
import requests  # noqa: E402

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

import link_transformation as link  # noqa: E402
import docgen_template_generate as generate  # noqa: E402
import docgen_template_manage as manage  # noqa: E402
from context_service._client import ContextClientError  # noqa: E402

manage.check_org = lambda org: None  # the tests below call the commands without an org
harness = Harness("docgen-context-tooling")
check = harness.check

TFRM = ("        <contextDefinitionTfrms>\n            <sourceTransformation>{}</sourceTransformation>\n"
        "            <type>dpe</type>\n        </contextDefinitionTfrms>\n")
BASE = ("<ContextDefinition>\n    <contextDefinitionVersions>\n{}        <contextMappings>x</contextMappings>\n"
        "    </contextDefinitionVersions>\n</ContextDefinition>\n")


def test_add_link_to_definition_with_no_links():
    xml = BASE.format("")
    out = link.add_link(xml, "DpeA")
    check("a link is added when none exist", link.linked_dpes(out) == ["DpeA"])
    check("the rest of the document is untouched", out.replace(out[out.index("<contextDefinitionTfrms>"):
          out.index("</contextDefinitionTfrms>") + 25], "").count("<contextMappings>x</contextMappings>") == 1)


def test_add_link_appends_after_existing_links():
    out = link.add_link(BASE.format(TFRM.format("DpeA")), "DpeB")
    check("existing links are kept, new one appended in order", link.linked_dpes(out) == ["DpeA", "DpeB"])
    check("the mappings block still follows the links", out.index("DpeB") < out.index("<contextMappings>"))


def _raises(fn, *args):
    try:
        fn(*args)
    except ContextClientError as exc:
        return str(exc)
    return None


def test_add_link_refuses_a_sixth_and_bad_xml():
    five = BASE.format("".join(TFRM.format(f"Dpe{i}") for i in range(5)))
    check("a sixth link is refused with the names", "Dpe0, Dpe1" in (_raises(link.add_link, five, "Dpe9") or ""))
    check("a document without a version block is refused", _raises(link.add_link, "<ContextDefinition/>", "DpeA") is not None)


def _run_link(linked, *argv, refuse=None, after=None, before=None, active=True):
    """Run the command against a fake org that links ``linked``: (exit code, deployed XML list, stderr, backups).

    ``before`` and ``after`` are what the org lists before and after the deploy when that is not what the XML says.
    """
    org = {"xml": BASE.format("".join(TFRM.format(d) for d in linked))}
    deployed, err = [], io.StringIO()

    def deploy(context, xml, target):
        deployed.append(xml)
        if refuse:
            raise ContextClientError(refuse)
        org["xml"] = xml

    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"RLM_OUTPUT_ROOT": tmp}), \
            mock.patch.object(link, "retrieve", lambda *a: org["xml"]), mock.patch.object(link, "deploy", deploy), \
            mock.patch.object(link, "read_links", lambda *a: [
                (d, "dpe", True) for d in (after if deployed else before) or link.linked_dpes(org["xml"])]), \
            mock.patch.object(link, "_context_id", lambda *a: "11O1"), mock.patch.object(link, "is_active", lambda *a: active), \
            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        try:
            code = link.main(["--target-org", "o", "--context", "Ctx", *argv])
        except SystemExit as exc:
            code = exc.code
        backups = len(list(Path(tmp).rglob("Ctx-*.contextDefinition")))
    return code, deployed, err.getvalue(), backups


def test_link_command():
    code, deployed, _, backups = _run_link(["DpeA"], "--dpe", "DpeB")
    check("linking deploys once and saves a copy first", code == 0 and len(deployed) == 1 and backups == 1)
    code, deployed, _, _ = _run_link(["DpeA"], "--dpe", "DpeA")
    check("an existing link is success without a deploy", code == 0 and not deployed)
    code, deployed, _, _ = _run_link(["DpeA"], "--dpe", "DpeB", "--dry-run")
    check("--dry-run deploys nothing", code == 0 and not deployed)
    code, _, err, _ = _run_link(["DpeA"], "--dpe", "DpeB", refuse="B is not active")
    check("a refused deploy is an error with its cause", code == 1 and "is not active" in err)
    code, _, err, _ = _run_link([], "--dpe", "DpeB", after=["Other"])
    check("a read-back that disagrees is an error", code == 1 and "Other" in err)
    code, _, err, _ = _run_link(["DpeA", "DpeB"], "--dpe", "DpeC", after=["DpeA", "DpeC"])
    check("an older link that is gone after the deploy is named", code == 1 and "not in the org: DpeB" in err, err)
    for extra in ((), ("--dry-run",)):
        code, deployed, err, backups = _run_link(["DpeA"], "--dpe", "DpeC", *extra, active=False)
        check(f"a deactivated context is refused {' '.join(extra)}, with what to do",
              code == 1 and not deployed and not backups and "is not active" in err and "activate it" in err, err)
    code, deployed, _, _ = _run_link(["DpeA", "DpeB"], "--dpe", "DpeC", before=["DpeA"])
    check("so does a link that the org no longer has", code == 1 and not deployed)
    code, deployed, err, _ = _run_link(["DpeA"], "--dpe", "DpeC", before=["DpeA", "DpeB"])
    check("a link that the copy lacks stops the run before the deploy, which would delete it",
          code == 1 and not deployed and "DpeA, DpeB" in err, err)
    code, deployed, _, _ = _run_link([f"Dpe{i}" for i in range(5)], "--dpe", "DpeB")
    check("a full definition is an error, not 'No change'", code == 1 and not deployed)
    for label, argv in (("a name with markup", ["--dpe", "a</x>"]), ("neither --dpe nor --list", []),
                        ("--list with --dpe", ["--list", "--dpe", "DpeA"]),
                        ("--remove, which would delete the DPE", ["--dpe", "DpeA", "--remove"])):
        check(f"{label} is refused", _run_link([], *argv)[0] == 2)


def test_link_from_an_installed_skill_folder_is_refused_before_the_deploy():
    deploy, out, err = mock.Mock(), io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ):
        os.environ.pop("RLM_OUTPUT_ROOT", None)
        skill = Path(tmp).resolve() / "context-service"  # installed alone: a SKILL.md and no clone above it
        (skill / "scripts").mkdir(parents=True)
        (skill / "SKILL.md").write_text("", encoding="utf-8")
        with mock.patch.object(link, "HERE", skill / "scripts"), mock.patch.object(Path, "cwd", return_value=skill), \
                mock.patch.object(link, "retrieve", lambda *a: BASE.format("")), mock.patch.object(link, "deploy", deploy), \
                mock.patch.object(link, "read_links", lambda *a: []), mock.patch.object(link, "is_active", lambda *a: True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = link.main(["--target-org", "o", "--context", "Ctx", "--dpe", "DpeA"])
        written = list(skill.rglob("*.contextDefinition"))
    check("run inside an installed skill with no RLM_OUTPUT_ROOT: refused, non-zero, nothing written",
          code != 0 and "RLM_OUTPUT_ROOT" in err.getvalue() and not written, repr((code, err.getvalue(), written)))
    check("...and the deploy is never called", not deploy.called, repr(deploy.call_args_list))


def _link_calls(argv, linked=(), retrieve=None, query=None, readback=None):
    """Run the command with ``sf`` itself stubbed: (exit code, the calls in order, stderr).

    ``retrieve`` is the CompletedProcess of a retrieve that fails, ``query`` that of a SOQL query that fails, ``readback`` that of one that fails after the deploy.
    """
    sent, now, err = [], list(linked), io.StringIO()

    def done(answer):
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(answer), stderr="")

    def sf(args, **kwargs):
        if args[1] == "project":
            sent.append(args[2])
            if args[2] == "retrieve":
                if retrieve:
                    return retrieve
                Path(args[args.index("--target-metadata-dir") + 1], "Ctx.contextDefinition").write_text(
                    BASE.format("".join(TFRM.format(d) for d in now)), encoding="utf-8")
            else:
                xml = Path(args[args.index("--metadata-dir") + 1], "contextDefinitions", "Ctx.contextDefinition")
                now[:] = link.linked_dpes(xml.read_text(encoding="utf-8"))
            return done({})
        if "/query?" in args[4]:
            sent.append("query")
            return ("deploy" in sent and readback) or query or done({"records": [{"Id": "11O1"}]})
        sent.append("links")
        return done({"contextDefinitionTransformations": [{"name": d} for d in now]})

    with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"RLM_OUTPUT_ROOT": tmp}), \
            mock.patch("subprocess.run", sf), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        code = link.main(["--target-org", "o", "--context", "Ctx", *argv])
    return code, sent, err.getvalue()


def test_link_calls_in_order():
    def failed(stdout="", stderr=""):
        return types.SimpleNamespace(returncode=1, stdout=stdout, stderr=stderr)

    denied = failed(json.dumps([{"errorCode": "INVALID_TYPE", "message": "denied"}]))
    no_sign_in = failed(stderr="No authorization information found")
    code, sent, err = _link_calls(["--dpe", "DpeA"], ["DpeA"], query=denied)
    check("a link that is there: the retrieve and nothing else, 0, also where queries are denied",
          code == 0 and sent == ["retrieve"], repr((code, sent, err)))
    code, sent, err = _link_calls(["--dpe", "DpeB"], ["DpeA"])
    check("a new link: the queries and the list of links come before the deploy, and the list again after it",
          code == 0 and sent == ["retrieve", "query", "links", "query", "query", "deploy", "query", "links"], repr((code, sent, err)))
    code, sent, err = _link_calls(["--dpe", "DpeB"], ["DpeA"], query=denied)
    check("a new link where queries are denied: no deploy, 1", code == 1 and "deploy" not in sent, repr((code, sent, err)))
    code, sent, err = _link_calls(["--dpe", "DpeB"], ["DpeA"], readback=no_sign_in)
    check("a sign-in lost after the deploy is 1, not 2", code == 1 and "deploy" in sent, repr((code, sent, err)))
    broken = failed(json.dumps({"message": "retrieve failed"}))
    for label, query in (("no sign-in", no_sign_in), ("queries that work", None)):
        code, sent, err = _link_calls(["--dpe", "DpeB"], retrieve=broken, query=query)
        check(f"a failed retrieve, {label}: no query after it, 1 with its own message",
              code == 1 and sent == ["retrieve"] and "retrieve failed" in err, repr((code, sent, err)))


def test_link_transport():
    calls = []

    def fake(args, **kwargs):
        calls.append(args)
        folder = Path(args[args.index("--target-metadata-dir") + 1]) if "retrieve" in args else None
        if folder:
            (folder / "unpackaged").mkdir()
            (folder / "unpackaged" / "Ctx.contextDefinition").write_text(BASE.format(""), encoding="utf-8")
        return types.SimpleNamespace(returncode=0, stdout="{}", stderr="")

    with mock.patch.object(link, "_run_sf", fake):
        check("retrieve returns the definition's XML", "contextMappings" in link.retrieve("Ctx", "o"))
        link.deploy("Ctx", BASE.format(""), "o")
    check("both calls name the org and never a token", all("--target-org" in c and "token" not in " ".join(c) for c in calls))
    with mock.patch.object(link, "_run_sf", lambda *a, **k: types.SimpleNamespace(returncode=0, stdout="{}", stderr="")):
        check("a definition that is not in the org is an error", "no metadata" in (_raises(link.retrieve, "Ctx", "o") or ""))
    refused = json.dumps({"result": {"details": {"componentFailures": {"fullName": "Ctx", "problem": "bad"}}}})
    with mock.patch.object(link, "_run_sf", lambda *a, **k: types.SimpleNamespace(returncode=1, stdout=refused, stderr="")):
        check("a refused deploy names the problem", "Ctx: bad" in (_raises(link.deploy, "Ctx", "<x/>", "o") or ""))


def test_read_links_finds_a_deactivated_definition():
    asked = []

    def soql(query, *, target_org):
        asked.append(query)
        return [{"Id": "11O1"}] if "'Ctx'" in query else []

    answer = {"contextDefinitionTransformations": [{"name": "DpeA", "transformationSourceType": "DPE", "isActive": True}]}
    with mock.patch.object(link, "soql_query", soql), mock.patch.object(link, "connect_get", lambda path, org: answer):
        check("the id comes from a query, not from the Connect list, which omits inactive definitions",
              link.read_links("Ctx", "o") == [("DpeA", "DPE", True)] and "FROM ContextDefinition" in asked[0])
        check("whether it is active is asked for that definition alone",
              link.is_active("Ctx", "o") is False and "IsActive = true" in asked[-1] and "'11O1'" in asked[-1])
        check("a definition that does not exist is an error", "not found" in (_raises(link.read_links, "Other", "o") or ""))


def test_a_refused_list_is_not_an_empty_one():
    with mock.patch.object(link, "_context_id", lambda *a: "11O1"), \
            mock.patch.object(link, "connect_get") as get:
        for answer in ({"isSuccess": False}, [{"errorCode": "NO"}], None):
            get.return_value = answer
            check(f"an answer without the list is an error: {answer}", "holds no list" in (_raises(link.read_links, "Ctx", "o") or ""))
    empty = {"contextDefinitionTransformations": [], "isSuccess": False}
    with mock.patch.object(link, "_context_id", lambda *a: "11O1"), mock.patch.object(link, "connect_get", lambda *a: empty):
        check("no links is an empty list, although isSuccess is false", link.read_links("Ctx", "o") == [])


def test_values_are_quoted():
    check("a value with a space stays one value", manage._field("F", "a b") == "F='a b'")
    check("an apostrophe switches the quotes", manage._field("F", "O'Brien") == 'F="O\'Brien"')
    try:
        manage._field("F", "a'b\"c")
        check("both kinds of quotes are refused", False)
    except SystemExit:
        check("both kinds of quotes are refused", True)


def _tmpl(active):
    return {"Id": "2dt1", "Name": "T", "IsActive": active, "Status": "Active" if active else "Draft"}


def _update_args(**kw):
    base = dict(target_org="o", dry_run=False, name="T", template_id=None, extract_odt=None, transform_odt=None, usage_type=None,
                mechanism=None, mapping_method=None, context_definition=None, context_mapping=None,
                context_filter=None, context_transformation="TestB4", custom_class=None, reactivate=False)
    base.update(kw)
    return types.SimpleNamespace(**base)


def _run_update(active, reactivate, edit_ok=True, up_ok=True):
    calls = []

    def fake_update(sobject, rid, values, org):
        calls.append(values)
        return edit_ok if values.startswith("ContextTransformationName") else up_ok or "IsActive=true" not in values

    with mock.patch.object(manage, "_resolve_template", lambda *a, **k: _tmpl(active)), \
            mock.patch.object(manage, "_sf_update", fake_update):
        try:
            manage.cmd_update(_update_args(reactivate=reactivate))
            code = 0
        except SystemExit as exc:
            code = exc.code
    return calls, code


def test_update_active_template_needs_reactivate_flag():
    calls, code = _run_update(active=True, reactivate=False)
    check("an active template is refused without --reactivate, nothing written", code == 1 and calls == [])


def test_update_reactivate_wraps_the_edit():
    calls, code = _run_update(active=True, reactivate=True)
    check("deactivate, edit, reactivate in that order",
          calls == ["IsActive=false Status=Draft", "ContextTransformationName='TestB4'",
                    "IsActive=true Status=Active"] and code == 0, repr(calls))


def test_failed_edit_still_reactivates():
    calls, code = _run_update(active=True, reactivate=True, edit_ok=False)
    check("a failed edit exits non-zero but leaves the template active",
          code == 1 and calls[-1] == "IsActive=true Status=Active", repr((calls, code)))
    with contextlib.redirect_stderr(io.StringIO()) as err, \
            mock.patch.object(manage, "run_query", lambda q, org, keys: [{"IsActive": False, "Status": "Draft"}]):
        calls, code = _run_update(active=True, reactivate=True, edit_ok=False, up_ok=False)
    check("when the reactivation fails too, no edit is called saved",
          code == 1 and "ERROR: reactivation failed" in err.getvalue(), err.getvalue())


def _interrupted(command, *, stop, refuse_up=False, stop_up=0):
    """``update --reactivate`` or ``replace`` of an active template whose middle step ends in ``stop``.

    ``stop`` is an exception to raise or, for ``replace``, a status code. ``stop_up`` is how many reactivations Ctrl-C hits.
    Returns (values written, posts, exit, stderr).
    """
    calls, posts, err = [], [], io.StringIO()

    def write(sobject, rid, values, org):
        calls.append(values)
        if values.startswith("ContextTransformationName"):
            raise stop
        if "IsActive=true" in values and calls.count(values) <= stop_up:
            raise KeyboardInterrupt
        return not (refuse_up and "IsActive=true" in values)

    def post(*a, **k):
        posts.append(calls[:])
        if isinstance(stop, int):
            return types.SimpleNamespace(status_code=stop, json=lambda: [{"errorCode": "X"}])
        raise stop

    argv = {"update": ["update", "T", "--context-transformation", "D", "--reactivate"],
            "replace": ["replace", "T", __file__], "upload": ["upload", "T", __file__]}[command]
    with mock.patch.object(manage, "_docx_bytes", lambda f: b"PK"), mock.patch.object(manage, "_find_library", lambda org: "058"), \
            mock.patch.object(manage, "_template_doc_id", lambda *a, **k: "069A"), \
            mock.patch.object(manage, "_ensure_content_link", lambda *a, **k: True), \
            mock.patch.object(manage, "_get_rest_auth", lambda org: ("https://x", "t")), \
            mock.patch.object(manage, "_resolve_template", lambda *a, **k: _tmpl(command != "upload")), \
            mock.patch.object(manage, "run_query", lambda q, org, keys: [{"IsActive": False, "Status": "Draft"}]), \
            mock.patch.object(manage, "_sf_update", write), mock.patch("requests.post", post), \
            mock.patch.object(sys, "argv", ["manage", *argv, "--target-org", "o"]), \
            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        try:
            manage.main()
            code = 0
        except SystemExit as exc:
            code = exc.code
        except BaseException as exc:  # a traceback is what the command must not end in
            code = repr(exc)
    return calls, posts, code, err.getvalue()


def test_an_interrupted_edit_does_not_leave_the_template_down():
    lost = requests.ConnectionError("connection lost")
    for command, stop, want in (("update", KeyboardInterrupt(), 130), ("replace", KeyboardInterrupt(), 130),
                                ("replace", lost, 1), ("replace", 400, 1)):
        what = f"{command}, {stop if isinstance(stop, int) else type(stop).__name__}"
        calls, _, code, err = _interrupted(command, stop=stop)
        check(f"{what}: deactivated, then active again, exit {want}",
              calls[0] == "IsActive=false Status=Draft" and calls[-1] == "IsActive=true Status=Active"
              and code == want and "To put it back" not in err, repr((calls, code, err)))
        calls, _, code, err = _interrupted(command, stop=stop, refuse_up=True)
        check(f"{what}: when that fails, the state and the command are printed",
              code not in (0, None) and "IsActive=False, Status=Draft" in err and "activate 2dt1 --target-org o" in err, repr((code, err)))


def test_ctrl_c_during_the_reactivation():
    up = "IsActive=true Status=Active"
    calls, _, code, err = _interrupted("replace", stop=400, stop_up=1)
    check("the reactivation is tried again when the template reads inactive", calls.count(up) == 2 and code == 130 and "To put it back" not in err, repr((calls, code, err)))
    calls, _, code, err = _interrupted("replace", stop=400, stop_up=2)
    check("a second Ctrl-C ends it with the state and the command", calls.count(up) == 2 and code == 1 and "To put it back" in err, err)


def test_the_state_decides_and_not_the_answer():
    def run(answers, states):
        """``_deactivated`` around an edit: (steps, exit code, stderr). An answer or a state may be an exception."""
        steps, err, left = [], io.StringIO(), list(states)

        def write(sobject, rid, values, org):
            steps.append(values.split()[0])
            answer = answers[values.split()[0]]
            if isinstance(answer, BaseException):
                raise answer
            return answer

        def query(q, org, keys):
            now = left.pop(0)
            if now is None:  # a failed read
                return None
            if isinstance(now, BaseException):
                raise now
            return [{"IsActive": now, "Status": "Active" if now else "Draft"}]

        with mock.patch.object(manage, "_sf_update", write), mock.patch.object(manage, "run_query", query), \
                contextlib.redirect_stderr(err):
            try:
                with manage._deactivated(_tmpl(True), "o"):
                    steps.append("edit")
                code = 0
            except SystemExit as exc:
                code = exc.code
            except KeyboardInterrupt:
                code = 130
        return steps, code, err.getvalue()

    off, on = "IsActive=false", "IsActive=true"
    steps, code, _ = run({off: False, on: True}, [True])
    check("a refused deactivation stops before the edit and writes nothing more", (steps, code) == ([off], 1), repr((steps, code)))
    steps, code, _ = run({off: False, on: True}, [False])
    check("one that went through although it was reported failed is undone", (steps, code) == ([off, on], 1), repr((steps, code)))
    _, code, err = run({off: True, on: False}, [True])
    check("a reactivation that reads back active is no error, and a line says so",
          code == 0 and err == "T (2dt1) reads back active.\n", err)
    steps, code, err = run({off: True, on: False}, [False])
    check("a failed reactivation after a finished edit says that the edit is saved",
          (steps, code) == ([off, "edit", on], 1) and "the edit is saved, but reactivation failed" in err, repr((steps, code, err)))
    steps, code, err = run({off: True, on: KeyboardInterrupt()}, [True])
    check("after Ctrl-C an activation is not sent again to a template that reads active",
          (steps, code) == ([off, "edit", on], 130) and "To put it back" not in err, repr((steps, code, err)))
    steps, code, err = run({off: True, on: KeyboardInterrupt()}, [None])
    check("after Ctrl-C and a failed read nothing is sent again, and the command is printed",
          (steps, code) == ([off, "edit", on], 1) and "could not be read" in err and "activate 2dt1 --target-org o" in err,
          repr((steps, code, err)))
    _, code, err = run({off: True, on: False}, [KeyboardInterrupt()])
    check("Ctrl-C while the state is read still prints the command",
          code == 1 and "could not be read" in err and "activate 2dt1 --target-org o" in err, err)


def test_a_refused_upload_is_a_failure():
    _, posts, code, err = _interrupted("upload", stop=400)
    check("upload exits 1 when the file is refused", len(posts) == 1 and code == 1 and "refused" in err, repr((code, err)))


def test_update_inactive_template_is_one_write():
    calls, code = _run_update(active=False, reactivate=False)
    check("an inactive template is edited directly", calls == ["ContextTransformationName='TestB4'"] and code == 0)


def _link_run(existing_docs, create_ok=True):
    queries, created = [], []

    def fake_query(q, org, keys):
        queries.append(q)
        if "ContentDocumentId = " in q:  # read-back after create
            return [{"Id": "x"}] if created else []
        return [{"Id": "r", "ContentDocumentId": d} for d in existing_docs]

    def fake_run(cmd, **k):
        created.append(cmd)
        out = '{"status":0,"result":{"id":"0aB000000000001AAA","success":%s}}' % ("true" if create_ok else "false")
        return types.SimpleNamespace(stdout=out, stderr="", returncode=0)

    with mock.patch.object(manage, "run_query", fake_query), mock.patch.object(manage.subprocess, "run", fake_run):
        ok = manage._ensure_content_link("2dt1", "T", "069A", "o")
    return ok, created


def test_ensure_content_link():
    ok, created = _link_run(["069A"])
    check("an existing link is left alone", ok and created == [])
    ok, created = _link_run([])
    check("a missing link is created with Name, then read back",
          ok and len(created) == 1 and "Name='T'" in " ".join(created[0]), repr(created))
    ok, created = _link_run([], create_ok=False)
    check("a failed create is reported False", ok is False)


def test_a_link_to_another_file_is_never_doubled():
    ok, created = _link_run(["069B"])
    check("a template linked to another file gets no second link", ok is False and created == [])


def test_template_file_is_the_linked_one():
    def doc(linked, override=None):
        rows = None if linked is None else [{"ContentDocumentId": d} for d in linked]
        with mock.patch.object(manage, "run_query", lambda q, org, keys: rows), \
                mock.patch.object(manage, "_find_content_doc", lambda *a, **k: "069ByName"):
            try:
                return manage._template_doc_id({"Id": "2dt1", "Name": "T"}, "058", "o", override)
            except SystemExit as exc:
                return exc.code
    check("the linked file wins over a newer file with the same name", doc(["069Own"]) == "069Own")
    check("without a link the name decides", doc([]) == "069ByName")
    check("a link query that failed is an error, not a missing link", doc(None) == 1)
    check("several linked files need --content-doc-id", doc(["069A", "069B"]) == 1 and doc(["069A", "069B"], "069B") == "069B")


def test_generate_uses_the_linked_file():
    def version(links):
        def query(q, org, keys=()):
            if "DocumentTemplateContentDoc" in q:
                return links
            if "FROM ContentVersion" in q:
                return [{"Id": "068Own" if "069Own" in q else "068ByName"}]
            return [{"Id": "069ByName"}]
        with mock.patch.object(generate, "run_query", query):
            return generate.resolve_content_version("2dt1", "T", "o")
    check("generation takes the linked file", version([{"ContentDocumentId": "069Own"}]) == "068Own")
    check("without a link the name decides", version([]) == "068ByName")
    for label, links in (("a failed link query", None), ("several links", [{"ContentDocumentId": d} for d in "AB"])):
        try:
            version(links)
            code = 0
        except SystemExit as exc:
            code = exc.code
        check(f"{label} stops the generation", code == 1)


def _failed_activation(fn, args, template_active):
    def post(url, **k):
        return types.SimpleNamespace(status_code=201, json=lambda: {"id": "068000000000001AAA", "success": True})
    refused = types.SimpleNamespace(status_code=400, json=list)
    with mock.patch.object(manage, "_docx_bytes", lambda f: b"PK"), \
            mock.patch.object(manage, "_find_library", lambda org: "058"), \
            mock.patch.object(manage, "_template_doc_id", lambda *a, **k: "069A"), \
            mock.patch.object(manage, "_ensure_content_link", lambda *a, **k: True), \
            mock.patch.object(manage, "_get_rest_auth", lambda org: ("https://x", "t")), \
            mock.patch.object(manage, "_resolve_template", lambda *a, **k: {"Id": "2dt1", "Name": "T", "IsActive": template_active}), \
            mock.patch.object(manage, "run_query", lambda q, org, keys: [{"ContentDocumentId": "069A"}] if "ContentVersion" in q else []), \
            mock.patch.object(manage, "_sf_update", lambda o, i, v, org: "IsActive=true" not in v), \
            mock.patch("requests.post", post), mock.patch("requests.patch", lambda *a, **k: refused):
        try:
            fn(args)
            return 0
        except SystemExit as exc:
            return exc.code


def test_failed_activation_is_a_failure():
    base = dict(target_org="o", dry_run=False, name="T", file=__file__, template_id=None, content_doc_id=None, mapping_method=None,
                mechanism=None, extract_odt=None, transform_odt=None, usage_type=None, activate=True)
    args = types.SimpleNamespace(**base, **{attr: None for attr, _ in manage.CONTEXT_OPTIONS})
    check("create --activate exits 1 when activation fails", _failed_activation(manage.cmd_create, args, False) == 1)
    check("replace exits 1 when the template stays inactive", _failed_activation(manage.cmd_replace, args, True) == 1)


def test_create_validates_context_options_before_upload():
    uploaded = []
    args = types.SimpleNamespace(target_org="o", dry_run=False, name="T", file="f.docx", mapping_method="ContextService",
                                 context_definition=None, context_mapping=None)
    with mock.patch.object(manage, "_docx_bytes", lambda f: b"PK"), \
            mock.patch.object(manage, "_find_library", lambda org: "058"), \
            mock.patch("requests.post", lambda *a, **k: uploaded.append(a)):
        try:
            manage.cmd_create(args)
            code = 0
        except SystemExit as exc:
            code = exc.code
    check("ContextService without definition and mapping exits 2 before any upload", code == 2 and not uploaded)


def test_upload_and_replace_stop_when_link_unverified():
    for fn in (manage.cmd_upload, manage.cmd_replace):
        posted = []
        args = types.SimpleNamespace(target_org="o", dry_run=False, name="T", template_id=None, file="f.docx", content_doc_id=None)
        with mock.patch.object(manage, "_docx_bytes", lambda f: b"PK"), \
                mock.patch.object(manage, "_resolve_template", lambda *a, **k: {"Id": "2dt1", "Name": "T", "IsActive": False}), \
                mock.patch.object(manage, "_find_library", lambda org: "058"), \
                mock.patch.object(manage, "_template_doc_id", lambda *a, **k: "069A"), \
                mock.patch.object(manage, "_get_rest_auth", lambda org: ("https://x", "t")), \
                mock.patch.object(manage, "_ensure_content_link", lambda *a, **k: False), \
                mock.patch("requests.post", lambda *a, **k: posted.append(a)):
            try:
                fn(args)
                code = 0
            except SystemExit as exc:
                code = exc.code
        check(f"{fn.__name__} exits 1 before any upload when the link is unverified", code == 1 and not posted)


def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
