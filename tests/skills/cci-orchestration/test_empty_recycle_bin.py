#!/usr/bin/env python3
"""Offline checks for skills/cci-orchestration/scripts/empty_recycle_bin.py.

    python tests/skills/cci-orchestration/test_empty_recycle_bin.py

No org needed: the Org client is replaced by a fake, and the SOAP parser is fed
the response shape the partner API returns (success, per-Id error, and fault).
"""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

REPO = Path(__file__).resolve().parent.parent.parent.parent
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


def answer(status, code=None):
    """One failed item of a composite/batch answer."""
    return {"statusCode": status, "result": [{"errorCode": code, "message": "why"}] if code else []}


def listed(*names):
    """Rows of a global describe: objects with a Recycle Bin."""
    return [{"name": n, "queryable": True, "undeletable": True} for n in names]


class FakeOrg:
    api_version = "68.0"

    def __init__(self, deleted, sobjects=None, reject=(), gone=()):
        self.deleted = deleted  # {object: [ids]}
        self.sobjects = listed(*{"Account": 1, "Quote": 1, "NoIsDeleted": 1, **deleted}) if sobjects is None else sobjects
        self.describes = 0
        self.reject = set(reject)  # Ids the purge refuses
        self.gone = set(gone)  # Ids already purged (still visible to queryAll)
        self.purge_calls = []

    def describe_global(self):
        self.describes += 1
        return self.sobjects

    def composite_batch(self, urls):
        assert len(urls) <= 25, "composite/batch takes 25 requests"
        out = []
        for u in urls:
            assert "WHERE%20IsDeleted%20%3D%20true" in u, u
            assert u.startswith(f"v{self.api_version}/queryAll/?q="), u  # /query/ leaves out deleted records
            name = unquote(u).split("FROM ")[1].split(" ")[0]
            assert self.lists(name), name
            if name == "NoIsDeleted":
                out.append(answer(400, "INVALID_FIELD"))
            else:
                out.append({"statusCode": 200, "result": {"totalSize": len(self.deleted.get(name, []))}})
        return out

    def query_all(self, soql):
        assert soql.endswith(" WHERE IsDeleted = true"), soql  # without it, live records would go to the purge
        name = soql.split("FROM ")[1].split(" ")[0]
        assert self.lists(name), name
        return [{"Id": i} for i in self.deleted[name]]

    def lists(self, name):  # in this spelling; the tests that call count_deleted() alone do no describe
        return not self.describes or name in [s["name"] for s in self.sobjects]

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
    assert erb.count_deleted(org, names, logs.append) == ({"Obj3": 4}, [])
    assert any("NoIsDeleted" in line for line in logs)


def test_explicit_objects_fail_when_their_count_query_fails():
    org = FakeOrg({"Obj3": ["a"]})
    raises_recycle_error(erb.run, org, ["Obj3", "NoIsDeleted"], [], False, lambda *_: None,
                         match="NoIsDeleted")


def tally(**counts):
    return {"purged": 0, "already": 0, "failed": 0, **counts}


def test_purge_chunks_at_200_and_reports_failures():
    ids = [f"001{i:012d}" for i in range(450)]
    org = FakeOrg({}, reject={ids[7]})
    done = tally()
    assert erb.purge(org, ids, done) == [{"id": ids[7], "errors": ["INSUFFICIENT_ACCESS"]}]
    assert [len(c) for c in org.purge_calls] == [200, 200, 50]
    assert done == tally(purged=449, failed=1)


def test_already_purged_rows_are_not_failures():
    org = FakeOrg({"Account": ["001A", "001B"]}, gone={"001A", "001B"})
    done = tally()
    assert erb.purge(org, ["001A", "001B"], done) == [] and done == tally(already=2)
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


def test_the_numbers_of_a_purge():
    # The read-back compares these lines of two runs.
    org = FakeOrg({"Account": ["A1", "A2", "A3", "A4"], "Quote": ["Q1", "Q2"]}, reject={"A2"}, gone={"A3", "Q2"})
    logs = []
    assert erb.run(org, ["Account", "Quote"], [], True, logs.append) == 1
    assert logs[-4:] == [
        "  FAILED Account A2: INSUFFICIENT_ACCESS",
        "  Account: purged 2, already purged 1, failed 1",
        "  Quote: purged 1, already purged 1, failed 0",
        "Purged 3 record(s); 2 already purged; 1 could not be purged.",
    ], logs
    org = FakeOrg({"Account": [f"A{i}" for i in range(8)]}, reject={f"A{i}" for i in range(8)})
    logs = []
    assert erb.run(org, ["Account"], [], True, logs.append) == 1
    assert sum("FAILED" in line for line in logs) == 5 and "  ... and 3 more Account failures" in logs, logs


def test_a_record_with_another_error_is_not_already_purged():
    org = FakeOrg({})
    org.empty_recycle_bin = lambda ids: [{"id": "A1", "success": False, "errors": ["no recycle bin entry found", "INSUFFICIENT_ACCESS"]}]
    done = tally()
    assert len(erb.purge(org, ["A1"], done)) == 1 and done == tally(failed=1), done


def result(i, success=True, *errors):
    return {"id": i, "success": success, "errors": list(errors)}


def test_a_failed_record_without_a_reason_is_a_failure():
    org = FakeOrg({"Account": ["A1", "A2"]})
    org.empty_recycle_bin = lambda ids: [result("A1"), result("A2", False)]
    logs = []
    assert erb.run(org, ["Account"], [], True, logs.append) == 1
    assert logs[-3:] == ["  FAILED Account A2: the API gave no reason", "  Account: purged 1, already purged 0, failed 1",
                         "Purged 1 record(s); 0 already purged; 1 could not be purged."], logs


def test_the_order_of_the_results_does_not_matter():
    org = FakeOrg({"Account": ["A1", "A2", "A3"]}, reject={"A2"}, gone={"A3"})
    whole, done = org.empty_recycle_bin, tally()
    org.empty_recycle_bin = lambda ids: whole(ids)[::-1]
    assert erb.purge(org, ["A1", "A2", "A3"], done) == [{"id": "A2", "errors": ["INSUFFICIENT_ACCESS"]}]
    assert done == tally(purged=1, already=1, failed=1), done


def test_an_answer_without_one_result_for_each_record_is_a_failed_call():
    ok, no, gone = result("A2"), result("A2", False, "INSUFFICIENT_ACCESS"), "no recycle bin entry found"
    a1, a3 = result("A1"), result("A3")
    odd = {
        "a duplicate, refused first": [a1, no, ok, a3], "a duplicate, refused last": [a1, ok, no, a3],
        "the same twice": [a1, ok, ok, a3], "a duplicate for a missing one": [a1, ok, ok],
        "one missing": [a1, ok], "only one": [a1],
        "another Id, purged": [a1, ok, a3, result("B9")], "another Id, refused": [a1, ok, a3, result("B9", False, "why")],
        "another Id, already purged": [a1, ok, a3, result("B9", False, gone)], "another Id for a missing one": [a1, ok, result("B9")],
        "no Id, purged": [a1, ok, a3, result(None)], "no Id, refused": [a1, ok, a3, result(None, False, "why")],
        "no Id for a missing one": [a1, ok, result(None)], "an empty Id": [a1, ok, a3, result("")],
    }
    for name, results in odd.items():
        # The call for AAA is whole: what it purged stays in the totals, the bad answer adds nothing.
        org = FakeOrg({"Account": ["A1", "A2", "A3"], "AAA": ["C1", "C2"]}, gone={"C2"})
        whole = org.empty_recycle_bin
        org.empty_recycle_bin = lambda ids: results if ids[0] == "A1" else whole(ids)
        code, out, err, _ = run_main("--objects", "AAA,Account", "--execute", org=org)
        assert code == 1 and "gave %d result(s) that are not one for each of the 3 records sent" % len(results) in err, (name, code, err)
        assert out.rstrip().endswith("Stopped at Account: purged 1, already purged 1, failed 0 before the failure."), (name, out)
        assert "FAILED" not in out and "  Account: purged" not in out, (name, out)


def test_a_malformed_answer_in_a_later_call_adds_nothing():
    org = FakeOrg({"Account": [f"A{i}" for i in range(450)]}, reject={"A3"})
    whole = org.empty_recycle_bin
    org.empty_recycle_bin = lambda ids: whole(ids)[1:] if ids[0] == "A200" else whole(ids)
    code, out, err, _ = run_main("--objects", "Account", "--execute", org=org)
    assert code == 1 and "gave 199 result(s)" in err and len(org.purge_calls) == 2, (code, err, len(org.purge_calls))
    assert out.rstrip().endswith("Stopped at Account: purged 199, already purged 0, failed 1 before the failure."), out


def test_a_lost_connection_prints_the_totals_too():
    from tasks import rlm_empty_recycle_bin as wrapper
    for exc in (erb.requests.Timeout("timed out"), erb.requests.ConnectionError("reset")):
        for name in ("query_all", "empty_recycle_bin"):
            def stopping():
                org = FakeOrg({"Account": ["A1"], "Quote": ["Q1"]})
                whole = getattr(org, name)
                setattr(org, name, lambda arg: (_ for _ in ()).throw(exc) if "Quote" in arg or arg == ["Q1"] else whole(arg))
                return org
            said = "Stopped at Quote: purged 1, already purged 0, failed 0 before the failure."
            code, out, err, _ = run_main("--objects", "Account,Quote", "--execute", org=stopping())
            assert code == 1 and out.rstrip().endswith(said) and err == f"ERROR: {exc}\n", (name, exc, out, err)
            infos, task = [], wrapper.EmptyRecycleBin.__new__(wrapper.EmptyRecycleBin)
            task.options = {"objects": "Account,Quote", "execute": True}
            task.org_config, task.logger = mock.Mock(), mock.Mock(info=infos.append)
            with mock.patch.object(wrapper.erb, "Org", lambda *a: stopping()):
                task._run_task()
            assert infos[-1] == said and task.logger.warning.call_count == 1, infos


def test_a_failure_partway_prints_what_is_already_purged():
    def stopping(name, at):
        org = FakeOrg({"Account": ["A1", "A2", "A3"], "Quote": [f"Q{i}" for i in range(250)]}, reject={"A2"}, gone={"A3"})
        whole = getattr(org, name)
        calls = []

        def call(arg):
            calls.append(arg)
            if len(calls) == at:
                raise erb.RecycleBinError("HTTP 503")
            return whole(arg)
        setattr(org, name, call)
        return org

    for name, at, said in (("empty_recycle_bin", 1, "Stopped at Account: purged 0, already purged 0, failed 0 before the failure."),
                           ("query_all", 2, "Stopped at Quote: purged 1, already purged 1, failed 1 before the failure."),
                           ("empty_recycle_bin", 3, "Stopped at Quote: purged 201, already purged 1, failed 1 before the failure.")):
        code, out, err, _ = run_main("--objects", "Account,Quote", "--execute", org=stopping(name, at))
        assert code == 1 and out.rstrip().endswith(said) and err == "ERROR: HTTP 503\n", (name, at, out, err)
        from tasks import rlm_empty_recycle_bin as wrapper
        infos, warnings, task = [], [], wrapper.EmptyRecycleBin.__new__(wrapper.EmptyRecycleBin)
        task.options = {"objects": "Account,Quote", "execute": True}
        task.org_config, task.logger = mock.Mock(), mock.Mock(info=infos.append, warning=warnings.append)
        with mock.patch.object(wrapper.erb, "Org", lambda *a: stopping(name, at)):
            task._run_task()
        assert infos[-1] == said and warnings == ["Recycle Bin purge failed (non-fatal): HTTP 503"], (infos, warnings)


def test_parse_success_and_error_results():
    text = soap(
        f"<emptyRecycleBinResponse {NS}>"
        "<result><id>001A</id><success>true</success></result>"
        "<result><id>001B</id><success>false</success>"
        "<errors><message>insufficient access</message><statusCode>INSUFFICIENT_ACCESS</statusCode></errors></result>"
        "<result><id>001C</id></result><result><id>001D</id><success>1</success></result>"
        "</emptyRecycleBinResponse>"
    )
    assert erb.parse_empty_response(200, text) == [
        {"id": "001A", "success": True, "errors": []},
        {"id": "001B", "success": False, "errors": ["insufficient access"]},
        {"id": "001C", "success": False, "errors": []},
        {"id": "001D", "success": False, "errors": []},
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
            code = erb.main([*(() if "--target-org" in args else ("--target-org", "an-org")), *args])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue(), asked


def everything():
    names = ("Account", "Quote")
    return FakeOrg({n: [f"{n}-1"] for n in names}, sobjects=listed(*names))


VALUE_OPTIONS = ("--target-org", "--objects", "--exclude", "--api-version")


def test_blank_values_are_refused_before_the_sign_in():
    empty = {o: (",", " , ", ",Quote", "Quote,", "Account,,Quote", "Account, ,Quote", "None", "Quote, None") for o in ("--objects", "--exclude")}
    for option, value, message in [(o, v, "is blank") for o in VALUE_OPTIONS for v in ("", " ", "\t\n")] + [
            (o, v, "has an empty name") for o, values in empty.items() for v in values]:
        message = f"{option} {message}"
        for execute in ((), ("--execute",)):
            org = everything()
            code, _, err, asked = run_main(option, value, *execute, org=org)
            assert code == 2 and message in err, (option, value, execute, code, err)
            assert asked == [] and org.purge_calls == [], (option, value, execute)


def test_an_option_given_twice_is_refused():
    twice = [(o, "Account", o, "Quote") for o in ("--objects", "--exclude")]
    twice += [("--target-org", "one-org", "--target-org", "another"), ("--api-version", "67.0", "--api-version", "68.0")]
    twice += [("--target-org", "x", "--target-org", "x")]
    for args in twice:
        for execute in ((), ("--execute",)):
            org = everything()
            code, _, err, asked = run_main(*args, *execute, org=org)
            assert code == 2 and f"{args[0]} is given more than once" in err, (args, execute, code, err)
            assert asked == [] and org.purge_calls == [], (args, execute)
    for option in VALUE_OPTIONS:  # a second value that is blank is refused as blank
        code, _, err, asked = run_main(option, "Account", option, "")
        assert code == 2 and f"{option} is blank" in err and asked == [], (option, code, err)
    org = everything()
    assert run_main("--execute", "--execute", org=org)[0] == 0 and len(org.purge_calls) == 2, "--execute twice is harmless"


def test_each_reading_of_the_options_starts_anew():
    # The script gives no option a default and reads its options once, so no other test sees what this holds: that
    # neither a default nor an earlier reading counts as a value given.
    p = erb.argparse.ArgumentParser()
    for option in VALUE_OPTIONS:
        p.add_argument(option, action=erb.Once, default="mine")
    names = [option[2:].replace("-", "_") for option in VALUE_OPTIONS]
    readings = [vars(p.parse_args([word for option in VALUE_OPTIONS for word in (option, value)])) for value in ("one", "two")]
    assert [[args[name] for name in names] for args in readings] == [["one"] * 4, ["two"] * 4], readings
    assert all(args[f"_{name}_given"] is True for args in readings for name in names), readings


def test_a_shortened_option_is_unknown():
    for args in (("--exe",), ("--exclude", "Account", "--excl", "Quote"), ("--obj", "Account"), ("--target", "x")):
        org = everything()
        code, _, err, asked = run_main(*args, org=org)
        assert code == 2 and "unrecognized arguments: --" in err and asked == [] and org.purge_calls == [], (args, code, err)


def test_the_org_s_own_spelling_is_used_and_shown():
    # FakeOrg takes a query only in the spelling of its describe. Two spellings are one object.
    for value in ("account", "ACCOUNT", "account,Account", "aCCOUNT,ACCOUNT,Account", "quote,ACCOUNT,Quote,account"):
        want = [["Account-1"], ["Quote-1"]][:len(set(value.lower().split(",")))]
        for execute in ((), ("--execute",)):
            org = everything()
            org.composite_batch = mock.Mock(side_effect=org.composite_batch)
            code, out, err, _ = run_main("--objects", value, *execute, org=org)
            assert code == 0 and org.purge_calls == (want if execute else []), (value, execute, out, err, org.purge_calls)
            [counted] = [c.args[0] for c in org.composite_batch.call_args_list]
            assert len(counted) == len(want), (value, counted)  # one count for each object
            assert out.count("  Account: 1\n") == 1 and f"Total deleted records: {len(want)}\n" in out, (value, out)
            assert "ACCOUNT" not in out and "account:" not in out, (value, out)
    for value in ("quote", "QUOTE,Quote"):
        for more in ((), ("--objects", "account,qUOTE")):
            org = everything()
            assert run_main("--exclude", value, *more, "--execute", org=org)[0] == 0 and org.purge_calls == [["Account-1"]], (value, more)


def test_a_name_the_org_does_not_list_is_refused():
    # Before, an --exclude name that matched nothing was ignored, and the object it was to keep was purged.
    for args, said in (
        (("--exclude", "Acount"), "Acount (in exclude)"),
        (("--exclude", "null"), "null (in exclude)"),
        (("--exclude", "none"), "none (in exclude)"),
        (("--exclude", "Quote,Acount"), "Acount (in exclude)"),
        (("--objects", "Account", "--exclude", "Acount"), "Acount (in exclude)"),
        (("--objects", "Acount"), "Acount (in objects)"),
        (("--objects", "Account,null"), "null (in objects)"),
        (("--exclude", "Acount,Acount,ACOUNT,Acount"), "Acount (in exclude), ACOUNT (in exclude)"),
        (("--objects", "Acount,Acount", "--exclude", "Acount"), "Acount (in objects), Acount (in exclude)"),
        (("--objects", "Acount,Quote,Qoute", "--exclude", "null,Account"), "Acount (in objects), Qoute (in objects), null (in exclude)"),
    ):
        for execute in ((), ("--execute",)):
            org = everything()
            org.composite_batch = mock.Mock(side_effect=AssertionError("counted"))
            code, out, err, _ = run_main(*args, *execute, org=org)
            assert code == 2 and err == f"ERROR: For this user and API version, the org lists no object named {said}. Nothing was purged\n", (args, execute, code, err)
            assert out == "Org: an-org (https://x.example)\n" and org.purge_calls == [], (args, execute, out)


def test_two_listed_names_that_differ_only_in_letter_case():
    # --exclude keeps both. --objects takes the one listed last, in a preview and in a purge.
    for pair in (("Foo__c", "FOO__c"), ("Kite__c", "\u212aite__c")):  # the Kelvin sign: its lower case is k
        typed = pair[0].lower()
        for names in (pair, pair[::-1]):
            def org():
                return FakeOrg({n: [f"id of {n}"] for n in (*names, "Quote")})
            for args in (("--exclude", typed), ("--exclude", typed, "--objects", f"{typed},Quote")):
                used = org()
                code, out, _, _ = run_main(*args, "--execute", org=used)
                assert code == 0 and used.purge_calls == [["id of Quote"]], (names, args, out, used.purge_calls)
                assert not any(f"  {n}: " in out for n in pair), (names, args, out)
            _, seen, _, _ = run_main("--objects", typed, org=org())
            used = org()
            code, out, _, _ = run_main("--objects", typed, "--execute", org=used)
            assert [n for n in pair if f"  {n}: 1\n" in seen] == [names[-1]], (names, seen)
            assert code == 0 and used.purge_calls == [[f"id of {names[-1]}"]], (names, used.purge_calls)


def test_a_listed_object_without_a_bin_is_a_known_name():
    rows = listed("Account", "Quote") + [{"name": "Setup", "queryable": True, "undeletable": False}, {"name": "Bare"}]
    for name in ("Setup", "setup", "Bare"):
        org = FakeOrg({"Account": ["A1"]}, sobjects=rows)
        code, out, err, _ = run_main("--exclude", name, "--execute", org=org)
        assert code == 0 and org.purge_calls == [["A1"]], (name, code, out, err)
    org = FakeOrg({"Setup": ["S1"]}, sobjects=rows)
    code, out, err, _ = run_main("--objects", "setup", org=org)
    assert code == 0 and "  Setup: 1\n" in out, (code, out, err)


GIVEN = ((), ("--objects", "Account"), ("--exclude", "Quote"), ("--objects", "Account,Quote", "--exclude", "Quote"))


def test_the_describe_is_read_once_per_run():
    for args in GIVEN:
        for execute in ((), ("--execute",)):
            org = everything()
            assert run_main(*args, *execute, org=org)[0] == 0 and org.describes == 1, (args, execute, org.describes)


def test_a_failed_describe_is_exit_1_with_nothing_counted():
    # Never "no such object": the names were not checked.
    from tasks import rlm_empty_recycle_bin as wrapper
    for exc in (erb.RecycleBinError("GET x/sobjects/ -> 503: down"), erb.requests.Timeout("timed out"), erb.requests.ConnectionError("reset")):
        for args in (*GIVEN, ("--exclude", "Acount"), ("--objects", "Acount")):
            org = everything()
            org.describe_global = mock.Mock(side_effect=exc)
            org.composite_batch = mock.Mock(side_effect=AssertionError("counted"))
            code, out, err, _ = run_main(*args, "--execute", org=org)
            assert code == 1 and err == f"ERROR: {exc}\n" and org.purge_calls == [], (exc, args, code, err)
            assert out == "Org: an-org (https://x.example)\n", (exc, args, out)
            warnings, task = [], wrapper.EmptyRecycleBin.__new__(wrapper.EmptyRecycleBin)
            task.options = {**{o[2:]: v for o, v in zip(args[::2], args[1::2])}, "execute": True}
            task.org_config, task.logger = mock.Mock(), mock.Mock(warning=warnings.append)
            with mock.patch.object(wrapper.erb, "Org", lambda *a: org):
                task._run_task()
            assert warnings == [f"Recycle Bin purge failed (non-fatal): {exc}"] and org.purge_calls == [], (exc, args, warnings)


def test_the_task_refuses_a_name_the_org_does_not_list():
    # In the default mode that is a warning, and nothing is purged. With fatal it fails.
    from tasks import rlm_empty_recycle_bin as wrapper
    for option, value in (("exclude", "null"), ("exclude", ["Quote", "Acount"]), ("objects", "Acount")):
        for execute, action in ((None, "preview"), (True, "purge")):
            for fatal in (None, True):
                org, warnings = everything(), []
                task = wrapper.EmptyRecycleBin.__new__(wrapper.EmptyRecycleBin)
                task.options = {option: value, "execute": execute, "fatal": fatal}
                task.org_config, task.logger = mock.Mock(), mock.Mock(warning=warnings.append)
                with mock.patch.object(wrapper.erb, "Org", lambda *a: org):
                    try:
                        error = task._run_task()
                    except Exception as exc:
                        error = str(exc)
                name = value if isinstance(value, str) else value[-1]
                said = f"For this user and API version, the org lists no object named {name} (in {option}). Nothing was purged"
                assert (error, warnings) == ((f"Recycle Bin {action} failed: {said}", []) if fatal else
                                             (None, [f"Recycle Bin {action} failed (non-fatal): {said}"])), (option, value, fatal, error, warnings)
                assert org.purge_calls == [], (option, value, execute, fatal)


def test_every_option_with_a_value_is_refused_twice():
    # Holds for an option added later too.
    made = {}
    with mock.patch.object(erb.argparse.ArgumentParser, "parse_args", lambda p, argv: made.update(p=p) or sys.exit(0)):
        assert run_main()[0] == 0
    options = {a.option_strings[0]: type(a) for a in made["p"]._actions if a.nargs is None}
    assert set(options) == set(VALUE_OPTIONS), options
    assert set(options.values()) == {erb.Once}, options


ODD_NAMES = ("Account Contact", "Account\tContact", "Account a", "Account.Name", "Account'", 'Account"', "Account;",
             "Account\nContact", "1Account", "_Account", "Ac-count", "Compte\u00e9")


def test_a_name_that_is_no_object_name_is_refused():
    for option in ("--objects", "--exclude"):
        for name in ODD_NAMES:
            for value in (name, f"Quote,{name}"):
                for execute in ((), ("--execute",)):
                    org = everything()
                    code, _, err, asked = run_main(option, value, *execute, org=org)
                    assert code == 2 and f"{option}: {name!r} is not an object name" in err, (option, value, execute, code, err)
                    assert asked == [] and org.purge_calls == [], (option, value, execute)


def test_white_space_and_empty_items_mean_the_same_to_script_and_task():
    # Space around a name goes. A blank value and an empty item are refused: an unset variable gives them.
    refused = "refused"
    for value, want in ((" Account , Quote ", ["Account", "Quote"]), ("Account\t,\nQuote\n", ["Account", "Quote"]),
                        ("Account,,Quote", refused), (",Account", refused), ("Account,", refused), (" , ", refused),
                        ("", refused), ("  ", refused), ("Account Quote", refused)):
        for option in ("objects", "exclude"):
            org = everything()
            code, _, _, asked = run_main(f"--{option}", value, org=org)
            assert (code == 2 and asked == []) if want == refused else code == 0, (option, value, code)
            with mock.patch.object(erb, "run", return_value=0) as run:
                run_main(f"--{option}", value, org=org)
            by_script = refused if want == refused else run.call_args.args[1 if option == "objects" else 2]
            err, calls, _ = _run_wrapper({option: value})
            by_task = refused if err else calls[-1][0 if option == "objects" else 1]
            assert by_script == by_task == want, (option, value, by_script, by_task)


def bad_names_in(node, where=""):
    """Every `objects` or `exclude` value under a use of the task in cumulusci.yml that the task would refuse."""
    found = []
    for option in ("objects", "exclude"):
        try:
            erb.object_names((node.get("options") or {}).get(option), option, ValueError)
        except ValueError as exc:
            found.append(f"{where}: {exc}")
    return found


def test_the_names_the_repository_passes_are_object_names():
    import yaml
    cci = yaml.safe_load((REPO / "cumulusci.yml").read_text())
    ours = {n for n, t in cci["tasks"].items() if (t or {}).get("class_path", "").endswith("rlm_empty_recycle_bin.EmptyRecycleBin")}
    uses = [(f"task {n}", cci["tasks"][n]) for n in ours]
    uses += [(f"flow {f} step {k}", step) for f, flow in cci["flows"].items()
             for k, step in ((flow or {}).get("steps") or {}).items() if (step or {}).get("task") in ours]
    assert "empty_recycle_bin" in ours and any(w.startswith("flow purge_recycle_bin") for w, _ in uses), uses
    assert [b for where, node in uses for b in bad_names_in(node, where)] == []
    # The commands on the reference page.
    page = (SCRIPT.parent.parent / "references" / "recycle-bin.md").read_text()
    values = re.findall(r"(?:--|-o )(?:objects|exclude) ([^\s`]+)", "\n".join(re.findall(r"```bash\n(.*?)```", page, re.S)))
    assert values and [b for v in values for b in bad_names_in({"options": {"objects": v}}, page)] == [], values
    # And a bad one is found.
    for good in ("Account", "Account,ns__Thing__c", ["Thing__c", "Quote"], None):
        assert bad_names_in({"options": {"objects": good, "exclude": good}}) == [], good
    for bad in ("Account Contact", ["Quote", "Account Contact"], "Account, Quote.Name", "", ",Quote", []):
        assert len(bad_names_in({"options": {"objects": bad, "exclude": bad}})) == 2, bad


def test_every_kind_of_object_name_is_taken():
    for name in ("Account", "Thing__c", "ns__Thing__c", "Thing__x", "Thing__Share", "Thing__History", "Thing2__mdt"):
        org = FakeOrg({name: ["1"], "Quote": ["2"]})
        code, out, err, _ = run_main("--objects", f"{name}, Quote", "--exclude", "Quote", "--execute", org=org)
        assert code == 0 and org.purge_calls == [["1"]], (name, code, out, err)
        code, out, err, _ = run_main("--objects", f"{name},Quote", "--exclude", name, "--execute", org=org)
        assert code == 0 and org.purge_calls[1:] == [["2"]], (name, code, out, err)


def test_a_space_for_a_comma_does_not_get_past_exclude():
    # On an org, "Account Contact" purged Account although it was excluded: Contact was read as an alias.
    org = everything()
    code, _, _, asked = run_main("--objects", "Account Contact", "--exclude", "Account", "--execute", org=org)
    assert code == 2 and asked == [] and org.purge_calls == [], (code, asked, org.purge_calls)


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
                for value, said in (("$UNSET", "is blank"), ("$UNSET,Quote", "has an empty name"), ("Quote,$UNSET", "has an empty name")):
                    p = shell(f'{option} "{value}" {execute}')
                    assert p.returncode == 2 and f"{option} {said}" in p.stderr, (option, value, execute, p.returncode, p.stderr)
                    assert not (Path(tmp) / "asked").exists(), (option, value, execute)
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
        ("a listed object refuses the count", 2, ("--objects", "Account,NoIsDeleted", "--execute"), dict(org=FakeOrg({"Account": ["001A"]}))),
        ("no sf", 2, purge, dict(auth=FileNotFoundError(2, "No such file or directory", "sf"))),
        ("no sign-in", 2, purge, dict(auth=erb.SfTokenError("no such org"))),
    ):
        code, out, err, _ = run_main(*args, **given)
        assert code == want, (label, code, out, err)
        assert ("ERROR: " in err) == (label in ("the API failed", "the network failed", "a listed object refuses the count", "no sf", "no sign-in")), (label, err)
        if label in ("previewed", "nothing to do", "a listed object refuses the count"):
            assert given["org"].purge_calls == [], label
        if label == "previewed":
            assert out.endswith("Dry run. Re-run with --execute to permanently purge them.\n"), out


# What orgs answered for objects that refuse the count, and answers that are a count that failed.
REFUSED = ((400, "INVALID_TYPE"), (400, "INVALID_FIELD"), (400, "INVALID_TYPE_FOR_OPERATION"), (400, "MALFORMED_QUERY"))
FAILED = ((400, "QUERY_TIMEOUT"), (400, "SOMETHING_NEW"), (400, None), (401, "INVALID_SESSION_ID"),
          (403, "REQUEST_LIMIT_EXCEEDED"), (404, "INVALID_TYPE"), (500, "MALFORMED_QUERY"), (503, None))


def test_only_a_known_refusal_is_not_a_failed_count():
    for given in REFUSED + FAILED:
        status, code = given
        said = f"HTTP {status} {code or '(no error code)'}"
        # asked for by name
        org = failing(everything(), Quote=given)
        rc, _, err, _ = run_main("--objects", "Account,Quote", "--execute", org=org)
        want = (2, f"ERROR: The org lists Quote but refuses to count its deleted records: {said}. Nothing was purged\n") if given in REFUSED \
            else (1, f"ERROR: cannot count deleted Quote: {said}\n")
        assert (rc, err) == want, (given, rc, err)
        assert org.purge_calls == [], given
        # found by the script
        org = failing(everything(), Quote=given)
        rc, out, _, _ = run_main("--execute", org=org)
        assert rc == (0 if given in REFUSED else 1), (given, rc, out)
        assert f"  {'skip' if given in REFUSED else 'NOT COUNTED'} Quote: {said}" in out, (given, out)
        assert org.purge_calls == [["Account-1"]], (given, org.purge_calls)


def failing(org, **statuses):
    """`org`, but the count of each object named in `statuses` gives that answer: a status, or (status, code)."""
    counts = org.composite_batch

    def batch(urls):
        names = [u.split("FROM%20")[1].split("%20")[0] for u in urls]
        given = {n: s if isinstance(s, tuple) else (s, None) for n, s in statuses.items()}
        return [answer(*given[n]) if n in given else item for n, item in zip(names, counts(urls))]

    org.composite_batch = batch
    return org


def test_an_object_that_could_not_be_counted_is_not_an_empty_bin():
    for execute in ((), ("--execute",)):
        org = failing(everything(), Account=503, Quote=503)
        code, out, _, _ = run_main(*execute, org=org)
        assert code == 1 and "empty" not in out and org.purge_calls == [], (execute, code, out)
        assert "NOT COUNTED Account: HTTP 503" in out and "NOT COUNTED Quote: HTTP 503" in out and "2 object(s) could not be counted" in out, out

        org = failing(everything(), Quote=503)
        code, out, _, _ = run_main(*execute, org=org)
        assert code == 1 and "NOT COUNTED Quote: HTTP 503" in out and "  Account: 1" in out, (execute, code, out)
        assert org.purge_calls == ([["Account-1"]] if execute else []), (execute, org.purge_calls)
        last = "0 could not be purged. 1 object(s) could not be counted." if execute else "Run it again before you purge."
        assert out.rstrip().endswith(last), (execute, out)

        # A refusal beside a failure does not hide it.
        org = failing(everything(), Account=(400, "MALFORMED_QUERY"), Quote=503)
        code, out, _, _ = run_main(*execute, org=org)
        assert code == 1 and "empty" not in out and org.purge_calls == [], (execute, code, out)
        assert "skip Account: HTTP 400 MALFORMED_QUERY" in out and "NOT COUNTED Quote: HTTP 503" in out and "1 object(s) could not be counted" in out, out


def test_a_named_object_exits_2_for_a_listed_code_only():
    # The help and the reference page name the codes. This keeps them and the list the same.
    listed = {code for _, code in REFUSED}
    exits_2 = erb.__doc__.split("\n  2  ")[1]
    page = (SCRIPT.parent.parent / "references" / "recycle-bin.md").read_text()
    skip = page.split("- **A `skip` line")[1].split("- **An object that you name**")[0]
    assert erb.REFUSALS == listed == set(re.findall(r"[A-Z]+(?:_[A-Z]+)+", exits_2)) == set(re.findall(r"`([A-Z]+(?:_[A-Z]+)+)`", skip))
    for execute in ((), ("--execute",)):
        for answer, want in (((400, "INVALID_TYPE_FOR_OPERATION"), 2), ((400, "A_CODE_NOBODY_LISTED"), 1), ((403, "INVALID_TYPE"), 1)):
            org = failing(everything(), Quote=answer)
            code, _, err, _ = run_main("--objects", "Account,Quote", *execute, org=org)
            assert code == want and f": HTTP {answer[0]} {answer[1]}" in err and "no object named" not in err, (answer, code, err)
            assert org.purge_calls == [], (answer, execute)


def test_a_failed_count_in_an_early_batch_is_kept():
    names = [f"Obj{i:02d}" for i in range(60)]  # three batches
    org = failing(FakeOrg({}, sobjects=[{"name": n, "queryable": True, "undeletable": True} for n in names]), Obj03=503, Obj59=503)
    code, out, _, _ = run_main("--execute", org=org)
    assert code == 1 and "2 object(s) could not be counted" in out and "empty" not in out, (code, out)


def test_the_api_version_reaches_the_org():
    for given, want in ((("--api-version", "67.0"), "67.0"), ((), None)):
        with mock.patch.object(erb, "org_auth", lambda alias: ("https://x.example", "t")), \
                mock.patch.object(erb, "Org", return_value=FakeOrg({})) as made, contextlib.redirect_stdout(io.StringIO()):
            assert erb.main(["--target-org", "an-org", "--objects", "Account", *given]) == 0
        assert made.call_args.args == ("https://x.example", "t", want), (given, made.call_args)


def test_an_object_that_refuses_the_count_is_skipped():
    no = (400, "MALFORMED_QUERY")
    for refusing, last in ((dict(Account=no), "0 could not be purged."), (dict(Account=no, Quote=no), "Nothing to do.")):
        org = failing(everything(), **refusing)
        code, out, _, _ = run_main("--execute", org=org)
        assert code == 0 and "skip Account: HTTP 400" in out and "NOT COUNTED" not in out and out.rstrip().endswith(last), (refusing, code, out)


def test_excluding_every_object_says_so():
    code, out, _, _ = run_main("--objects", "Account", org=FakeOrg({}))
    assert code == 0 and "Every selected object" not in out and "Recycle Bin is empty" in out, (code, out)
    for args in (("--objects", "Account", "--exclude", "account"), ("--exclude", "Account,Quote")):
        org = everything()
        code, out, _, _ = run_main(*args, "--execute", org=org)
        assert code == 0 and "Every selected object is excluded" in out and "empty" not in out and org.purge_calls == [], (args, code, out)


def test_task_reports_an_object_that_could_not_be_counted():
    from tasks import rlm_empty_recycle_bin as wrapper
    for execute in (None, True):
        for fatal in (None, True):
            warnings, infos, task = [], [], wrapper.EmptyRecycleBin.__new__(wrapper.EmptyRecycleBin)
            task.options = {"execute": execute, "fatal": fatal}
            task.org_config = mock.Mock()
            task.logger = mock.Mock(warning=warnings.append, info=infos.append)
            with mock.patch.object(wrapper.erb, "Org", lambda *a: failing(everything(), Quote=503)):
                try:
                    error = task._run_task()
                except Exception as exc:
                    error = str(exc)
            if not execute:  # no advice to purge after a list that is not complete
                assert infos[-2:] == ["Dry run, and the list is not complete. Run it again before you purge.",
                                      "Preview only: nothing was purged."], infos
            if fatal:
                assert error == "Some Recycle Bin records could not be purged or counted." and warnings == [], (execute, error, warnings)
            else:
                assert error is None and warnings == ["Some Recycle Bin records could not be purged or counted (non-fatal)."], (execute, error, warnings)


def test_missing_requests_is_said_before_any_org_call():
    with mock.patch.object(erb, "requests", None):
        code, out, err, asked = run_main("--objects", "Account", "--execute")
    assert code == 2 and "-m pip install requests" in err and out == "" and asked == [], (code, out, err)
    # A Python that really has no such package: -S leaves out site-packages.
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    p = subprocess.run([sys.executable, "-S", str(SCRIPT), "--target-org", "an-org"], capture_output=True, text=True, env=env)
    assert p.returncode == 2 and "-m pip install requests" in p.stderr and "Traceback" not in p.stderr, (p.returncode, p.stderr)


def test_no_token_in_an_error():
    for args, given in (
        (("--objects", "Quote"), dict(org=failing(everything(), Quote=503))),
        (("--objects", "Quote"), dict(org=failing(everything(), Quote=(400, "INVALID_TYPE")))),
        ((), dict(org=failing(everything(), Quote=503))),
    ):
        code, out, err, _ = run_main(*args, **given)
        assert code != 0 and "SECRET" not in out + err, (args, out, err)


def test_the_org_is_printed_and_the_token_is_not():
    for execute in ((), ("--execute",)):
        _, out, err, _ = run_main("--objects", "Account", *execute, org=FakeOrg({"Account": ["001A"]}))
        assert out.startswith("Org: an-org (https://x.example)\n"), out
        assert "SECRET-TOKEN" not in out + err


def http(status=200, body=None, text=""):
    """A stand-in for a requests answer; without a body, one that is not JSON."""
    return mock.Mock(status_code=status, text=text,
                     json=mock.Mock(return_value=body) if body is not None else mock.Mock(side_effect=ValueError("no JSON")))


def org_answering(*answers, api_version="68.0"):
    """A real Org on a stand-in session that gives these answers in turn; org.sent holds the calls."""
    session = mock.Mock(headers={})
    session.get.side_effect = session.post.side_effect = list(answers)
    with mock.patch.object(erb.requests, "Session", return_value=session):
        org = erb.Org("https://x.example/", "SECRET-TOKEN", api_version)
    org.sent = session
    return org


def test_http_errors_raise_and_name_the_call():
    for status in (400, 401, 404, 500, 503):
        raises_recycle_error(org_answering(http(status, [], "why")).describe_global, match=f"GET .*/sobjects/ -> {status}: why")
        raises_recycle_error(org_answering(http(status, {"results": []}, "why")).composite_batch, ["u"], match=f"composite/batch -> {status}: why")
    for call, name in ((lambda o: o.describe_global(), "sobjects"), (lambda o: o.composite_batch(["u"]), "composite/batch"),
                       (lambda o: o.query_all("SELECT Id FROM Account"), "queryAll")):
        raises_recycle_error(call, org_answering(http(200)), match=f"{name}.*not JSON")


def test_an_answer_in_another_shape_is_a_failed_call():
    odd = ({}, [], "text", 7, {"x": None}, {"x": {}}, {"x": "ab"}, {"x": [None]}, {"x": ["ab"]}, {"x": [{}, 1]})
    for key, call, named in (("sobjects", lambda o: o.describe_global(), "global describe"),
                             ("results", lambda o: o.composite_batch(["u"]), "composite/batch"),
                             ("records", lambda o: o.query_all("SELECT Id FROM Account"), "queryAll")):
        for answer in odd:
            body = {key: answer["x"], "done": True} if isinstance(answer, dict) and "x" in answer else answer
            raises_recycle_error(call, org_answering(http(200, body)), match=f"{named} gave an answer without the expected list")
    for body in ({"sobjects": [{"queryable": True, "undeletable": True}]}, {"sobjects": [{"name": None}]}):
        raises_recycle_error(org_answering(http(200, body)).describe_global, match="global describe")
    for page in ({"records": [{"Name": "x"}], "done": True}, {"records": []}, {"records": [], "done": False},
                 {"records": [], "done": False, "nextRecordsUrl": None}):
        raises_recycle_error(org_answering(http(200, page)).query_all, "SELECT Id FROM Account", match="queryAll gave")
    for versions in ({}, [], [{}], [{"version": 68}], [{"version": "x"}], "68.0"):
        raises_recycle_error(lambda: org_answering(http(200, versions), api_version=None), match="GET /services/data/ gave")


def test_only_an_integer_of_zero_or_more_is_a_count():
    odd = [{"statusCode": 200, "result": r} for r in (None, {}, [], "3", 3, {"totalSize": None}, {"totalSize": "3"},
                                                     {"totalSize": 1.0}, {"totalSize": True}, {"totalSize": -1}, [{"totalSize": 1}])]
    odd += [{"statusCode": 200}, {}, {"statusCode": 204, "result": {"totalSize": 1}}, {"statusCode": 400, "result": None},
            {"statusCode": 400, "result": ["INVALID_TYPE"]}, {"statusCode": 400, "result": [{"errorCode": ["INVALID_TYPE"]}]},
            {"statusCode": 400, "result": {"errorCode": "INVALID_TYPE"}}]
    for item in odd:
        for execute in ((), ("--execute",)):
            for named in ((), ("--objects", "Account,Quote")):
                org = everything()
                org.composite_batch = lambda urls: [item] * len(urls)
                code, out, err, _ = run_main(*named, *execute, org=org)
                assert code == 1 and "empty" not in out and org.purge_calls == [], (item, code, out, err)
                assert ("cannot count deleted Account: HTTP" in err) if named else ("NOT COUNTED Account: HTTP" in out), (item, out, err)
                if item.get("statusCode") == 200:
                    assert "HTTP 200 without a count" in out + err, (item, out, err)


def test_a_count_for_another_number_of_objects_is_a_failed_call():
    whole = everything().composite_batch
    for change in (lambda items: [], lambda items: items[:1], lambda items: items + items[:1]):
        for execute in ((), ("--execute",)):
            for named in ((), ("--objects", "Account,Quote")):
                org = everything()
                org.composite_batch = lambda urls: change(whole(urls))
                code, out, err, _ = run_main(*named, *execute, org=org)
                assert code == 1 and "result(s) for 2 objects" in err and "empty" not in out and org.purge_calls == [], (code, out, err)


def test_what_the_client_sends():
    org = org_answering(http(200, [{"version": "9.0"}, {"version": "68.0"}, {"version": "67.0"}]), api_version=None)
    assert org.api_version == "68.0"  # as a number: "9.0" is the largest text
    pages = [{"records": [{"Id": "1"}], "done": False, "nextRecordsUrl": "/next/2"},
             {"records": [{"Id": "2"}], "done": False, "nextRecordsUrl": "/next/3"}, {"records": [{"Id": "3"}], "done": True}]
    org = org_answering(*(http(200, p) for p in pages))
    assert org.query_all("SELECT Id FROM Account") == [{"Id": "1"}, {"Id": "2"}, {"Id": "3"}]
    base = "https://x.example"
    assert [c.args[0] for c in org.sent.get.call_args_list] == [f"{base}/services/data/v68.0/queryAll/", f"{base}/next/2", f"{base}/next/3"]
    batch = org_answering(http(200, {"results": [{"statusCode": 200}]}))
    assert batch.composite_batch(["v68.0/a"]) == [{"statusCode": 200}]
    [call] = batch.sent.post.call_args_list
    assert call.kwargs["json"] == {"haltOnError": False, "batchRequests": [{"method": "GET", "url": "v68.0/a"}]}, call
    text = soap(f"<emptyRecycleBinResponse {NS}><result><id>A1</id><success>true</success></result></emptyRecycleBinResponse>")
    with mock.patch.object(erb.requests, "post", return_value=http(200, text=text)) as post:
        assert org.empty_recycle_bin(["A1"]) == [{"id": "A1", "success": True, "errors": []}]
    calls = [*org.sent.get.call_args_list, *batch.sent.post.call_args_list, post.call_args]
    for call in calls:  # a token in a URL ends in logs and proxies
        assert "SECRET-TOKEN" not in f"{call.args[0]} {call.kwargs.get('params')}" and call.kwargs["timeout"], call
    assert org.sent.headers == {"Authorization": "Bearer SECRET-TOKEN"} and "SECRET-TOKEN" in post.call_args.kwargs["data"].decode()


def test_a_describe_without_a_candidate_is_not_an_empty_bin():
    for sobjects in ([], [{"name": "Account"}], [{"name": "Account", "queryable": True, "undeletable": False}]):
        # With names too: a describe without a candidate is a wrong answer, so it says nothing about a name.
        for args in ((), ("--execute",), ("--exclude", "Account", "--execute"), ("--objects", "Account"),
                     ("--objects", "Account", "--execute"), ("--objects", "Quote", "--exclude", "Acount", "--execute")):
            org = FakeOrg({"Account": ["A1"]}, sobjects=sobjects)
            code, out, err, _ = run_main(*args, org=org)
            assert code == 1 and "lists no object with a Recycle Bin" in err and "named" not in err, (sobjects, args, code, err)
            assert out == "Org: an-org (https://x.example)\n" and org.purge_calls == [], (sobjects, args, out)


def test_a_failed_version_lookup_obeys_fatal_in_the_task():
    from tasks import rlm_empty_recycle_bin as wrapper
    for fatal in (None, True):
        warnings, task = [], wrapper.EmptyRecycleBin.__new__(wrapper.EmptyRecycleBin)
        task.options = {"fatal": fatal, "execute": True}
        task.org_config = mock.Mock(instance_url="https://x.example", access_token="t")
        task.logger = mock.Mock(warning=warnings.append)
        session = mock.Mock(headers={}, get=mock.Mock(return_value=http(503, text="down")))
        with mock.patch.object(wrapper.erb.requests, "Session", return_value=session):
            try:
                error = task._run_task()
            except Exception as exc:
                error = str(exc)
        said = "failed: GET https://x.example/services/data/ -> 503: down"
        assert (error, warnings) == ((f"Recycle Bin purge {said}", []) if fatal else
                                     (None, [f"Recycle Bin purge {said.replace('failed', 'failed (non-fatal)', 1)}"])), (error, warnings)


def test_help_and_page_say_to_run_one_plain_command():
    # Agents add `; echo "exit=$?"`, and a strict allowlist then refuses the whole chain.
    page = (SCRIPT.parent.parent / "references" / "recycle-bin.md").read_text().split("## Preview, then purge")[1].split("\n1. ")[0]
    said = ("Run it as one plain command, with nothing chained or piped: no `; echo`, no `&&`, no `| tail`. A permission rule "
            "that allows this command refuses a chain that contains it, and the output itself says what the run did.")
    for text in (erb.__doc__, page):
        assert said in " ".join(text.split()), text


def test_the_access_line():
    assert [line for line in erb.__doc__.splitlines() if line.startswith("Org access:")] == ["Org access: deletes."]


def test_a_run_leaves_no_file_in_the_skill():
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")}
    with tempfile.TemporaryDirectory() as tmp:
        skill = Path(tmp) / "skill"
        shutil.copytree(SCRIPT.parent.parent, skill, ignore=shutil.ignore_patterns("__pycache__"))
        sf = Path(tmp) / "sf"
        sf.write_text("#!/bin/sh\nexit 1\n")
        sf.chmod(0o755)
        before = sorted(skill.rglob("*"))
        script = str(skill / "scripts" / SCRIPT.name)
        for args, code in ((["--help"], 0), (["--target-org", "an-org"], 2)):  # the second gets as far as the sign-in
            p = subprocess.run([sys.executable, script, *args], capture_output=True, text=True, cwd=tmp,
                               env={**env, "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"})
            assert p.returncode == code, (args, p.stdout, p.stderr)
        assert sorted(skill.rglob("*")) == before, sorted(set(skill.rglob("*")) - set(before))


def test_the_import_gives_the_bytecode_setting_back():
    # The task imports the script inside the CumulusCI process.
    code = ("import sys; sys.dont_write_bytecode = sys.argv[1] == 'True'; "
            "import tasks.rlm_empty_recycle_bin; print(sys.dont_write_bytecode)")
    for value in ("True", "False"):
        p = subprocess.run([sys.executable, "-c", code, value], capture_output=True, text=True, cwd=REPO)
        assert p.stdout.strip() == value, (value, p.stdout, p.stderr)
    # And when a helper cannot be imported.
    code = ("import sys, runpy; sys.modules['sf_token'] = None\n"
            "try: runpy.run_path(sys.argv[1])\nexcept ImportError: print(sys.dont_write_bytecode)")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    p = subprocess.run([sys.executable, "-c", code, str(SCRIPT)], capture_output=True, text=True, cwd=REPO, env=env)
    assert p.stdout.strip() == "False", (p.stdout, p.stderr)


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
    # A blank objects or exclude is refused (next to the other bad options, below): only a name that is left
    # out, or null, is the default.
    for options, expected in (
        ({}, ([], [], False)),
        ({"execute": "", "fatal": "  "}, ([], [], False)),
        ({"objects": None, "exclude": None, "execute": None}, ([], [], False)),
        ({"objects": ["Account", "Contact"], "exclude": ["Case"]}, (["Account", "Contact"], ["Case"], False)),
        ({"execute": "  "}, ([], [], False)),
        ({"execute": False}, ([], [], False)),
        ({"execute": "false"}, ([], [], False)),
        ({"execute": True}, ([], [], True)),
        ({"execute": "true"}, ([], [], True)),
        ({"objects": "Account", "execute": True}, (["Account"], [], True)),
        ({"objects": " Account , Contact ", "execute": " false "}, (["Account", "Contact"], [], False)),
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
        *(({option: value, "execute": True}, f"{option} must be object names") for option in ("objects", "exclude")
          for value in (0, True, {"Account": 1}, ["Account", None], [["Account"]])),
        *(({option: value, "execute": True}, f"{option} has an empty name") for option in ("objects", "exclude")
          # "None": CumulusCI puts that text for a $project_config value that is not set.
          for value in ("", "  ", ",", ",Quote", "Quote,", "Account,,Quote", [], [""], ["Quote", " "], "None", "None,Quote", ["None", "Quote"])),
        *(({option: value, "execute": True}, f"{option}: {name!r} is not an object name")
          for option in ("objects", "exclude") for name in ODD_NAMES for value in (name, ["Quote", name])),
    ):
        err, calls, warnings = _run_wrapper(options)
        assert err and needle in err, (options, err)
        assert calls == [] and warnings == [], (options, calls, warnings)


# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402

if __name__ == "__main__":
    sys.exit(Harness("empty recycle bin").run_tests(globals()))
