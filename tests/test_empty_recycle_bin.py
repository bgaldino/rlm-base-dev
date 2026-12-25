#!/usr/bin/env python3
"""Offline checks for skills/cci-orchestration/scripts/empty_recycle_bin.py.

    python tests/test_empty_recycle_bin.py

No org needed: the Org client is replaced by a fake, and the SOAP parser is fed
the response shape the partner API returns (success, per-Id error, and fault).
"""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
SCRIPT = REPO / "skills" / "cci-orchestration" / "scripts" / "empty_recycle_bin.py"
sys.path.insert(0, str(SCRIPT.parent))

import empty_recycle_bin as erb  # noqa: E402

NS = 'xmlns="urn:partner.soap.sforce.com"'


def raises_recycle_error(fn, *args, match=""):
    try:
        fn(*args)
    except erb.RecycleBinError as exc:
        assert re.search(match, str(exc)), str(exc)
        return
    raise AssertionError("expected RecycleBinError")


def soap(body):
    return (
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
        f"<soapenv:Body>{body}</soapenv:Body></soapenv:Envelope>"
    )


class FakeOrg:
    api_version = "68.0"

    def __init__(self, deleted, sobjects=None, reject=(), gone=()):
        self.deleted = deleted  # {object: [ids]}
        self.sobjects = sobjects or []
        self.reject = set(reject)  # Ids the purge refuses
        self.gone = set(gone)  # Ids already purged (still visible to queryAll)
        self.purge_calls = []

    def describe_global(self):
        return self.sobjects

    def composite_batch(self, urls):
        out = []
        for u in urls:
            name = u.split("FROM%20")[1].split("%20")[0]
            if name == "NoIsDeleted":
                out.append({"statusCode": 400, "result": []})
            else:
                out.append({"statusCode": 200, "result": {"totalSize": len(self.deleted.get(name, []))}})
        return out

    def query_all(self, soql):
        name = soql.split("FROM ")[1].split(" ")[0]
        return [{"Id": i} for i in self.deleted[name]]

    def empty_recycle_bin(self, ids):
        self.purge_calls.append(list(ids))
        out = []
        for i in ids:
            if i in self.gone:
                out.append({"id": i, "success": False,
                            "errors": ["invalid record id; no recycle bin entry found"]})
            elif i in self.reject:
                out.append({"id": i, "success": False, "errors": ["INSUFFICIENT_ACCESS"]})
            else:
                out.append({"id": i, "success": True, "errors": []})
        return out


def test_candidates_need_queryable_and_undeletable():
    sobjects = [
        {"name": "Account", "queryable": True, "undeletable": True},
        {"name": "Setup", "queryable": True, "undeletable": False},
        {"name": "Hidden", "queryable": False, "undeletable": True},
    ]
    assert erb.candidate_objects(sobjects) == ["Account"]


def test_count_batches_and_skips_zero_and_rejected():
    names = [f"Obj{i}" for i in range(30)] + ["NoIsDeleted"]
    org = FakeOrg({"Obj3": ["a"] * 4})
    logs = []
    assert erb.count_deleted(org, names, logs.append) == {"Obj3": 4}
    assert any("NoIsDeleted" in line for line in logs)


def test_explicit_objects_fail_when_their_count_query_fails():
    org = FakeOrg({"Obj3": ["a"]})
    raises_recycle_error(erb.run, org, ["Obj3", "NoIsDeleted"], [], False, lambda *_: None,
                         match="NoIsDeleted")


def test_purge_chunks_at_200_and_reports_failures():
    ids = [f"001{i:012d}" for i in range(450)]
    org = FakeOrg({}, reject={ids[7]})
    failures, already = erb.purge(org, ids)
    assert [len(c) for c in org.purge_calls] == [200, 200, 50]
    assert failures == [{"id": ids[7], "errors": ["INSUFFICIENT_ACCESS"]}]
    assert already == 0


def test_already_purged_rows_are_not_failures():
    org = FakeOrg({"Account": ["001A", "001B"]}, gone={"001A", "001B"})
    assert erb.purge(org, ["001A", "001B"]) == ([], 2)
    assert erb.run(org, ["Account"], [], execute=True, log=lambda *_: None) == 0


def test_dry_run_purges_nothing():
    org = FakeOrg({"Account": ["001A", "001B"]})
    assert erb.run(org, ["Account"], [], execute=False, log=lambda *_: None) == 0
    assert org.purge_calls == []


def test_execute_purges_across_objects_and_honours_exclude():
    org = FakeOrg({"Account": ["001A"], "Quote": ["0Q0A", "0Q0B"], "Skip": ["xx"]})
    rc = erb.run(org, ["Account", "Quote", "Skip"], ["skip"], execute=True, log=lambda *_: None)
    assert rc == 0
    assert sorted(i for c in org.purge_calls for i in c) == ["001A", "0Q0A", "0Q0B"]


def test_execute_exit_code_1_on_partial_failure():
    org = FakeOrg({"Account": ["001A", "001B"]}, reject={"001B"})
    assert erb.run(org, ["Account"], [], execute=True, log=lambda *_: None) == 1


def test_empty_bin_is_a_clean_no_op():
    org = FakeOrg({"Account": []})
    assert erb.run(org, ["Account"], [], execute=True, log=lambda *_: None) == 0
    assert org.purge_calls == []


def test_parse_success_and_error_results():
    text = soap(
        f"<emptyRecycleBinResponse {NS}>"
        "<result><id>001A</id><success>true</success></result>"
        "<result><id>001B</id><success>false</success>"
        "<errors><message>insufficient access</message><statusCode>INSUFFICIENT_ACCESS</statusCode></errors></result>"
        "</emptyRecycleBinResponse>"
    )
    assert erb.parse_empty_response(200, text) == [
        {"id": "001A", "success": True, "errors": []},
        {"id": "001B", "success": False, "errors": ["insufficient access"]},
    ]


def test_parse_fault_raises():
    text = soap("<soapenv:Fault><faultcode>sf:INVALID_SESSION_ID</faultcode>"
                "<faultstring>INVALID_SESSION_ID: expired</faultstring></soapenv:Fault>")
    raises_recycle_error(erb.parse_empty_response, 500, text, match="INVALID_SESSION_ID")


def test_parse_non_xml_and_empty_raise():
    raises_recycle_error(erb.parse_empty_response, 502, "<html>bad gateway")
    raises_recycle_error(erb.parse_empty_response, 200, soap(f"<emptyRecycleBinResponse {NS}/>"))


def run_main(*args, org=None, auth=None):
    """main() with org_auth and Org replaced; return (exit code, stdout, stderr, sign-ins asked for)."""
    asked = []

    def fake_auth(alias):
        asked.append(alias)
        if auth:
            raise auth
        return "https://x.example", "SECRET-TOKEN"

    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(erb, "org_auth", fake_auth), mock.patch.object(erb, "Org", lambda *a: org), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = erb.main(["--target-org", "an-org", *args])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue(), asked


def everything():
    names = ("Account", "Quote")
    return FakeOrg({n: [f"{n}-1"] for n in names}, sobjects=[{"name": n, "queryable": True, "undeletable": True} for n in names])


def test_blank_values_are_refused_before_the_sign_in():
    for option, message in (("--objects", "--objects names no object"), ("--exclude", "--exclude names no object"),
                            ("--target-org", "--target-org is blank")):
        for value in ("", " ") + (() if option == "--target-org" else (",", " , ")):
            for execute in ((), ("--execute",)):
                org = everything()
                code, _, err, asked = run_main(option, value, *execute, org=org)
                assert code == 2 and message in err, (option, value, execute, code, err)
                assert asked == [] and org.purge_calls == [], (option, value, execute)


def test_an_option_given_twice_is_refused():
    for option in ("--objects", "--exclude"):
        for execute in ((), ("--execute",)):
            org = everything()
            code, _, err, asked = run_main(option, "Account", option, "Quote", *execute, org=org)
            assert code == 2 and f"{option} is given more than once" in err, (option, execute, code, err)
            assert asked == [] and org.purge_calls == [], (option, execute)


def test_unset_shell_variable_is_refused():
    # A real shell and a stand-in `sf` that leaves a mark: nothing may ask it for a sign-in.
    with tempfile.TemporaryDirectory() as tmp:
        sf = Path(tmp) / "sf"
        sf.write_text('#!/bin/sh\ntouch "$(dirname "$0")/asked"\nexit 1\n')
        sf.chmod(0o755)
        env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}

        def shell(tail):
            return subprocess.run(["/bin/sh", "-c", f'unset UNSET; "$0" "$1" --target-org an-org {tail}', sys.executable, str(SCRIPT)],
                                  capture_output=True, text=True, env=env, cwd=tmp)

        for option in ("--objects", "--exclude"):
            for execute in ("", "--execute"):
                p = shell(f'{option} "$UNSET" {execute}')
                assert p.returncode == 2 and f"{option} names no object" in p.stderr, (option, execute, p.returncode, p.stderr)
                assert not (Path(tmp) / "asked").exists(), (option, execute)
        assert shell("--objects Account").returncode == 2 and (Path(tmp) / "asked").exists(), "the stand-in is not reached"
        sf.chmod(0o644)
        env["PATH"] = tmp
        p = shell("--objects Account")
        assert p.returncode == 2 and "ERROR: the sf CLI is missing or cannot be run" in p.stderr and "Traceback" not in p.stderr, p.stderr


def test_exclude_reaches_the_purge():
    org = everything()
    code, out, _, _ = run_main("--exclude", "quote", "--execute", org=org)
    assert code == 0 and org.purge_calls == [["Account-1"]], (code, out, org.purge_calls)


def test_objects_left_out_covers_every_object():
    org = FakeOrg({"Account": ["001A"]}, sobjects=[{"name": "Account", "queryable": True, "undeletable": True}])
    code, out, _, _ = run_main("--execute", org=org)
    assert code == 0 and org.purge_calls == [["001A"]], (code, out)


def test_exit_codes():
    def broken(error):
        org = FakeOrg({"Account": ["001A"]})
        org.query_all = mock.Mock(side_effect=error)
        return org

    purge = ("--objects", "Account", "--execute")
    for label, want, args, given in (
        ("previewed", 0, purge[:2], dict(org=FakeOrg({"Account": ["001A"]}))),
        ("purged", 0, purge, dict(org=FakeOrg({"Account": ["001A"]}))),
        ("nothing to do", 0, purge, dict(org=FakeOrg({}))),
        ("a record could not be purged", 1, purge, dict(org=FakeOrg({"Account": ["001A"]}, reject={"001A"}))),
        ("the API failed", 1, purge, dict(org=broken(erb.RecycleBinError("GET x -> 500")))),
        ("the network failed", 1, purge, dict(org=broken(erb.requests.ConnectionError("no route")))),
        ("a name the org rejects", 2, ("--objects", "Account,NoIsDeleted", "--execute"), dict(org=FakeOrg({"Account": ["001A"]}))),
        ("no sf", 2, purge, dict(auth=FileNotFoundError(2, "No such file or directory", "sf"))),
        ("no sign-in", 2, purge, dict(auth=erb.SfTokenError("no such org"))),
    ):
        code, out, err, _ = run_main(*args, **given)
        assert code == want, (label, code, out, err)
        assert ("ERROR: " in err) == (label in ("the API failed", "the network failed", "a name the org rejects", "no sf", "no sign-in")), (label, err)
        if label in ("previewed", "nothing to do", "a name the org rejects"):
            assert given["org"].purge_calls == [], label


def test_only_a_400_is_a_rejected_name():
    # 400 is what an org answered for every name it refused; nothing else has been seen for one.
    for status, want in ((400, 2), (401, 1), (403, 1), (404, 1), (500, 1), (503, 1)):
        org = FakeOrg({"Account": ["001A"]})
        org.composite_batch = lambda urls: [{"statusCode": status, "result": []} for _ in urls]
        code, _, err, _ = run_main("--objects", "Account", "--execute", org=org)
        assert code == want and f"HTTP {status}" in err and org.purge_calls == [], (status, code, err)


def test_missing_requests_is_said_before_any_org_call():
    with mock.patch.object(erb, "requests", None):
        code, out, err, asked = run_main("--objects", "Account", "--execute")
    assert code == 2 and "-m pip install requests" in err and out == "" and asked == [], (code, out, err)
    # A Python that really has no such package: -S leaves out site-packages.
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    p = subprocess.run([sys.executable, "-S", str(SCRIPT), "--target-org", "an-org"], capture_output=True, text=True, env=env)
    assert p.returncode == 2 and "-m pip install requests" in p.stderr and "Traceback" not in p.stderr, (p.returncode, p.stderr)


def test_the_org_is_printed_and_the_token_is_not():
    for execute in ((), ("--execute",)):
        _, out, err, _ = run_main("--objects", "Account", *execute, org=FakeOrg({"Account": ["001A"]}))
        assert out.startswith("Org: an-org (https://x.example)\n"), out
        assert "SECRET-TOKEN" not in out + err


def test_task_imports_the_script_from_the_skill():
    # As CumulusCI loads it: by class_path, from the repository root. One process holds one copy of a
    # helper, the one imported first, so `except SfTokenError` works in every task whichever came first.
    code = """if 1:
        import importlib, os, sys, yaml
        sys.path.insert(0, os.getcwd())
        def task():
            path = yaml.safe_load(open("cumulusci.yml", encoding="utf-8"))["tasks"]["empty_recycle_bin"]["class_path"]
            module, name = path.rsplit(".", 1)
            getattr(importlib.import_module(module), name)
            return sys.modules[module].erb
        def helper():
            sys.path.insert(0, os.path.join(os.getcwd(), "scripts"))
            import sf_token
            return sf_token
        if sys.argv[1] == "task":
            erb, token = task(), helper()
        else:
            token = helper(); erb = task()
        assert erb.SfTokenError is token.SfTokenError
        print(os.path.relpath(erb.__file__), os.path.relpath(token.__file__))
    """
    folder = "skills/cci-orchestration/scripts"
    for first, source in (("task", f"{folder}/_shared/sf_token.py"), ("helper", "scripts/sf_token.py")):
        p = subprocess.run([sys.executable, "-c", code, first], capture_output=True, text=True, cwd=REPO)
        assert p.stdout.split() == [f"{folder}/empty_recycle_bin.py", source], (first, p.stdout, p.stderr)


def test_task_wrapper_declares_org():
    from tasks.rlm_empty_recycle_bin import EmptyRecycleBin
    assert EmptyRecycleBin.salesforce_task is True


def _run_wrapper(options, run_rc=0, run_error=None, infos=None):
    """Run EmptyRecycleBin._run_task with erb.Org and erb.run stubbed; return (error, calls, warnings).

    `infos`, a list, collects the info log lines."""
    import types

    from tasks import rlm_empty_recycle_bin as wrapper

    calls, warnings = [], []

    def fake_run(org, objects, exclude, execute, log):
        calls.append((objects, exclude, execute))
        if run_error:
            raise run_error
        return run_rc

    task = wrapper.EmptyRecycleBin.__new__(wrapper.EmptyRecycleBin)
    task.options = options
    task.org_config = types.SimpleNamespace(instance_url="https://x", access_token="t")
    task.logger = types.SimpleNamespace(info=lambda m: infos is None or infos.append(m), warning=warnings.append)
    with mock.patch.object(wrapper.erb, "Org", lambda *a: calls.append("org") or "ORG"), \
            mock.patch.object(wrapper.erb, "run", fake_run):
        try:
            task._run_task()
            return None, calls, warnings
        except Exception as exc:
            return str(exc), calls, warnings


def test_task_wrapper_options_blank_padded_and_lists():
    # todo 488: a list was stringified ("['A', 'B']" split into "['A'" and "'B']"), a padded
    # " true " read as false. Without execute the task previews: a purge has to be asked for.
    for options, expected in (
        ({}, ([], [], False)),
        ({"objects": "", "exclude": "  ", "execute": "", "fatal": "  "}, ([], [], False)),
        ({"objects": None, "exclude": None, "execute": None}, ([], [], False)),
        ({"objects": ["Account", "Contact"], "exclude": ["Case"]}, (["Account", "Contact"], ["Case"], False)),
        ({"execute": "  "}, ([], [], False)),
        ({"execute": False}, ([], [], False)),
        ({"execute": "false"}, ([], [], False)),
        ({"execute": True}, ([], [], True)),
        ({"execute": "true"}, ([], [], True)),
        ({"objects": "Account", "execute": True}, (["Account"], [], True)),
        ({"objects": " Account ,, Contact ", "execute": " false "}, (["Account", "Contact"], [], False)),
        ({"execute": "off"}, ([], [], False)),
        ({"execute": 0}, ([], [], False)),
        ({"execute": " TRUE "}, ([], [], True)),
    ):
        err, calls, _ = _run_wrapper(options)
        # Each case expects the script's run() to be called: no call fails it.
        assert err is None and calls == ["org", expected], (options, err, calls)


def test_build_asks_for_the_purge():
    # The task previews by default, so a build purges only because something passes execute. The build
    # harness and its TUI run each prepare_rlm_org step as `cci flow|task run <name>` and refuse
    # a step that sets options, so the option has to sit inside a flow the step calls, never on the step.
    import yaml

    from tasks.soql_utils import option_flag

    cci = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
    base = cci["tasks"]["empty_recycle_bin"].get("options") or {}
    assert "execute" not in base, "the task must preview when run by hand"

    def callers(kind, name):
        return [(flow, step) for flow, body in cci["flows"].items()
                for step in body["steps"].values() if step.get(kind) == name]

    [(flow, step)] = callers("task", "empty_recycle_bin")
    assert flow == "purge_recycle_bin", flow
    assert step.get("when") == "org_config.scratch", step  # run by hand on another org: no purge
    options = {**base, **(step.get("options") or {})}
    assert option_flag(options.get("execute"), "execute") is True, step
    assert set(options) == {"execute"}, step  # every object
    err, calls, _ = _run_wrapper(options)
    assert err is None and calls == ["org", ([], [], True)], (err, calls)

    [(build, build_step)] = callers("flow", "purge_recycle_bin")
    assert build == "prepare_rlm_org", build
    assert build_step == {"flow": "purge_recycle_bin"}, build_step


def test_task_wrapper_preview_ends_with_how_to_purge():
    infos = []
    _run_wrapper({}, infos=infos)
    assert infos == ["Preview only: nothing will be purged.",
                     "Preview only: nothing was purged. To purge with this task, pass -o execute true."], infos
    infos = []
    _run_wrapper({"execute": True}, infos=infos)
    assert infos == [], infos


def test_task_wrapper_failure_names_what_was_tried():
    for execute, word in ((None, "preview"), (True, "purge")):
        options = {} if execute is None else {"execute": execute}
        err, _, warnings = _run_wrapper(options, run_error=RuntimeError("boom"))
        assert err is None and warnings == [f"Recycle Bin {word} failed (non-fatal): boom"], warnings
        err, _, _ = _run_wrapper({**options, "fatal": True}, run_error=RuntimeError("boom"))
        assert err == f"Recycle Bin {word} failed: boom", err


def test_task_wrapper_fatal_padded_and_blank():
    err, _, warnings = _run_wrapper({"fatal": " true "}, run_rc=1)
    assert err and "could not be purged" in err, err
    for blank in ("", "  ", None, "false"):
        err, calls, warnings = _run_wrapper({"fatal": blank}, run_rc=1)
        assert err is None and calls and warnings, (blank, err, calls, warnings)


def test_task_wrapper_refuses_bad_options_by_name_before_any_request():
    # Read outside the try, so a refusal fails the task instead of becoming a non-fatal warning.
    for options, needle in (
        ({"execute": ["true"]}, "execute must be a single value"),
        ({"execute": "maybe"}, "execute must be true or false"),
        ({"fatal": ["true"]}, "fatal must be a single value"),
        ({"fatal": "maybe"}, "fatal must be true or false"),
        ({"objects": 0}, "objects must be a comma-separated string"),
        ({"objects": ["Account", None]}, "objects items must be names"),
        ({"exclude": [" ", ""]}, "exclude contains no names"),
    ):
        err, calls, warnings = _run_wrapper(options)
        assert err and needle in err, (options, err)
        assert calls == [] and warnings == [], (options, calls, warnings)


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

if __name__ == "__main__":
    sys.exit(Harness("empty recycle bin").run_tests(globals()))
