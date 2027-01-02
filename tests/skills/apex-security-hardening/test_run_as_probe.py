#!/usr/bin/env python3
"""Offline checks for skills/apex-security-hardening/scripts/run_as_probe.py: the generated Apex and the sf commands.

Run:  python tests/skills/apex-security-hardening/test_run_as_probe.py

No org needed: `subprocess.run` is replaced by a fake that answers the three sf calls
(create the class, run the test, delete the class).
"""
import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("run_as_probe", ROOT / "skills" / "apex-security-hardening" / "scripts" / "run_as_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

ORG = "my-alias"
USER = "probe.user@example.org"
SOQL = "SELECT Id FROM Contract WHERE CustomerSignedTitle = 'East'"


def done(payload, code=0):
    return subprocess.CompletedProcess([], code, json.dumps(payload), "")


def failed_run(message):
    return {"status": 100, "result": {"tests": [
        {"Outcome": "Fail", "Message": message, "StackTrace": "Class.X.probe: line 1"}]}}


class FakeSf:
    """Answers create / run / delete in order and records each argv and stdin."""

    def __init__(self, create=None, run=None, delete=None):
        self.calls = []
        self.create = create or done({"status": 0, "result": {"id": "01pFAKE", "success": True}})
        self.run = run or done(failed_run(
            'System.AssertException: Assertion Failed: RUNAS_PROBE_RESULT {"userModeRows": 1, "systemModeRows": 2}'), 100)
        self.delete = delete or done({"status": 0, "result": {"id": "01pFAKE", "success": True}})

    def __call__(self, argv, input=None, **kwargs):
        self.calls.append((argv, input))
        if argv[1:4] == ["api", "request", "rest"]:
            return self.create
        if argv[1:4] == ["apex", "run", "test"]:
            return self.run
        if argv[1:4] == ["data", "delete", "record"]:
            return self.delete
        raise AssertionError(f"unexpected sf call {argv}")


def run_main(argv, fake):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(probe.subprocess, "run", fake), \
            mock.patch.object(probe.shutil, "which", return_value="/usr/bin/sf"), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = probe.main(argv)
    return code, out.getvalue(), err.getvalue()


class ApexSourceTest(unittest.TestCase):
    def test_apex_str_escapes_quotes_backslashes_and_newlines(self):
        self.assertEqual(probe.apex_str("it's"), "'it\\'s'")
        self.assertEqual(probe.apex_str("a\\b"), "'a\\\\b'")
        self.assertEqual(probe.apex_str("a\nb"), "'a\\nb'")

    def test_class_is_a_see_all_data_test_that_runs_as_the_user(self):
        src = probe.build_apex("TmpRunAsProbe_1", USER, SOQL)
        self.assertTrue(src.startswith("@isTest(SeeAllData=true)\nprivate class TmpRunAsProbe_1 {"))
        self.assertIn("System.runAs(u)", src)
        self.assertIn("Database.query(soql, AccessLevel.USER_MODE)", src)
        self.assertIn("Database.query(soql, AccessLevel.SYSTEM_MODE)", src)
        self.assertIn("System.assert(false, 'RUNAS_PROBE_RESULT ' + JSON.serialize(out));", src)

    def test_user_lookup_is_dynamic_soql(self):
        # Static SOQL on User in a Tooling-created class compiled against a schema without IsActive.
        src = probe.build_apex("TmpRunAsProbe_1", USER, SOQL)
        self.assertNotRegex(src, r"\[\s*SELECT[^\]]*FROM\s+User\b")
        self.assertIn("Database.query('SELECT Id, Username FROM User '", src)

    def test_inputs_land_only_in_string_literals(self):
        hostile = "x'); delete [SELECT Id FROM Account]; //"
        src = probe.build_apex("TmpRunAsProbe_1", hostile, hostile, "update", "Contract", {"Name": hostile})
        self.assertNotIn(hostile, src.replace(probe.apex_str(hostile), ""))
        self.assertIn("String username = " + probe.apex_str(hostile) + ";", src)
        self.assertIn("String soql = " + probe.apex_str(hostile) + ";", src)
        self.assertIn("String insertValues = " + probe.apex_str(json.dumps({"Name": hostile})) + ";", src)

    def test_dml_and_insert_are_user_mode_and_partial(self):
        src = probe.build_apex("TmpRunAsProbe_1", USER, SOQL, "delete", "Contract", {"Status": "Draft"})
        self.assertIn("Database.update(rows, false, AccessLevel.USER_MODE)", src)
        self.assertIn("Database.delete(rows, false, AccessLevel.USER_MODE)", src)
        self.assertIn("Database.insert(rec, false, AccessLevel.USER_MODE)", src)
        self.assertIn("String dml = 'delete';", src)

    def test_crud_objects_come_from_the_query_and_the_insert(self):
        self.assertEqual(probe.query_object(SOQL), "Contract")
        self.assertIsNone(probe.query_object(""))
        src = probe.build_apex("TmpRunAsProbe_1", USER, SOQL, "", "Account", {})
        self.assertIn(probe.apex_str(json.dumps(["Contract", "Account"])), src)
        src = probe.build_apex("TmpRunAsProbe_1", USER, SOQL, "", "Contract", {})
        self.assertIn(probe.apex_str(json.dumps(["Contract"])), src)

    def test_query_object_is_the_outer_from_not_a_subquerys(self):
        self.assertEqual(probe.query_object("SELECT Id, (SELECT Id FROM Contacts) FROM Account"), "Account")
        self.assertEqual(probe.query_object(
            "SELECT Id, (SELECT Id, (SELECT Id FROM X) FROM Contacts) FROM Account WHERE Name != 'a'"), "Account")
        self.assertEqual(probe.query_object("SELECT COUNT() FROM Contract"), "Contract")
        src = probe.build_apex("TmpRunAsProbe_1", USER, "SELECT Id, (SELECT Id FROM Contacts) FROM Account")
        self.assertIn(probe.apex_str(json.dumps(["Account"])), src)

    def test_an_unknown_object_is_reported_not_thrown(self):
        # Schema.describeSObjects throws on an invalid name, so the probe would die before reporting.
        src = probe.build_apex("TmpRunAsProbe_1", USER, SOQL, "", "NoSuchObject__x", {})
        self.assertNotIn("describeSObjects", src)
        self.assertIn("Schema.SObjectType t = Schema.getGlobalDescribe().get(n);", src)
        self.assertIn("crud.put(n, 'unknown object');", src)
        self.assertIn("throw new IllegalArgumentException('unknown object ' + insertObject);", src)

    def test_class_name_has_the_temporary_prefix_and_fits(self):
        name = probe.class_name(datetime(2026, 11, 30, 1, 2, 3, tzinfo=timezone.utc))
        self.assertEqual(name, "TmpRunAsProbe_20261130010203")
        self.assertLessEqual(len(name), 40)


class CommandTest(unittest.TestCase):
    def test_commands_use_target_org_and_never_a_token(self):
        cmds = [probe.create_cmd(ORG, "68.0"), probe.run_cmd(ORG, "TmpRunAsProbe_1"),
                probe.delete_cmd(ORG, "01pFAKE")]
        for cmd in cmds:
            self.assertEqual(cmd[-2:], ["--target-org", ORG])
            joined = " ".join(cmd).lower()
            for bad in ("token", "--sid", "session"):
                self.assertNotIn(bad, joined)

    def test_create_posts_to_the_tooling_api_from_stdin(self):
        self.assertEqual(probe.create_cmd(ORG, "68.0")[:9], [
            "api", "request", "rest", "/services/data/v68.0/tooling/sobjects/ApexClass",
            "--method", "POST", "--body", "-", "--target-org"])

    def test_run_is_synchronous_for_the_one_class(self):
        cmd = probe.run_cmd(ORG, "TmpRunAsProbe_1")
        self.assertEqual(cmd[:5], ["apex", "run", "test", "--class-names", "TmpRunAsProbe_1"])
        self.assertIn("--synchronous", cmd)

    def test_delete_goes_through_the_tooling_api(self):
        self.assertEqual(probe.delete_cmd(ORG, "01pFAKE")[:7], [
            "data", "delete", "record", "--use-tooling-api", "--sobject", "ApexClass", "--record-id"])

    def test_api_version_is_the_projects(self):
        project = json.loads((ROOT / "sfdx-project.json").read_text())
        self.assertEqual(probe.repo_api_version(), project["sourceApiVersion"])

    def test_preview_prints_the_plan_and_calls_nothing(self):
        out = io.StringIO()
        with mock.patch.object(probe, "sf_json", side_effect=AssertionError("called the org")), \
                mock.patch.object(probe.shutil, "which", return_value=None), \
                mock.patch("sys.stdout", out):
            code = probe.main(["--target-org", ORG, "--username", USER, "--query", SOQL,
                               "--api-version", "67.0", "--preview"])
        self.assertEqual(code, 0)
        self.assertIn("TmpRunAsProbe_", out.getvalue())
        self.assertIn("sf api request rest /services/data/v67.0/tooling/sobjects/ApexClass", out.getvalue())

    def _preview(self, *extra):
        out = io.StringIO()
        with mock.patch.object(probe, "sf_json", side_effect=AssertionError("called the org")), \
                mock.patch.object(probe.shutil, "which", return_value=None), \
                mock.patch.object(probe, "repo_api_version", return_value=None), \
                mock.patch("sys.stdout", out):
            code = probe.main(["--target-org", ORG, "--username", USER, "--query", SOQL,
                               "--preview", *extra])
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_preview_with_keep_class_lists_no_delete(self):
        self.assertIn("delete record", self._preview("--api-version", "67.0"))
        self.assertNotIn("delete record", self._preview("--api-version", "67.0", "--keep-class"))

    def test_preview_lists_the_org_display_call_when_the_version_is_looked_up(self):
        self.assertIn("sf org display", self._preview())
        self.assertNotIn("sf org display", self._preview("--api-version", "67.0"))

    def test_unreadable_org_version_exits_2_with_the_cli_reason(self):
        err = io.StringIO()
        with mock.patch.object(probe, "sf_json", side_effect=probe.ProbeError("no authorization")), \
                mock.patch.object(probe.shutil, "which", return_value="/usr/bin/sf"), \
                mock.patch.object(probe, "repo_api_version", return_value=None), \
                mock.patch("sys.stderr", err):
            code = probe.main(["--target-org", ORG, "--username", USER, "--query", SOQL])
        self.assertEqual(code, 2)
        self.assertIn("no authorization", err.getvalue())

    def test_sf_json_failure_for_an_unknown_org_carries_the_cli_message(self):
        err = io.StringIO()
        failed = {"status": 1, "name": "NamedOrgNotFoundError", "message": "No authorization information found for no-such-org"}
        with mock.patch.object(probe, "sf_json", return_value=failed), \
                mock.patch.object(probe.shutil, "which", return_value="/usr/bin/sf"), \
                mock.patch.object(probe, "repo_api_version", return_value=None), \
                mock.patch("sys.stderr", err):
            code = probe.main(["--target-org", ORG, "--username", USER, "--query", SOQL])
        self.assertEqual(code, 2)
        self.assertIn("No authorization information found", err.getvalue())

    def test_blank_api_version_exits_2(self):
        with mock.patch.object(probe.shutil, "which", return_value="/usr/bin/sf"), \
                mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as ctx:
            probe.main(["--target-org", ORG, "--username", USER, "--query", SOQL, "--api-version", ""])
        self.assertEqual(ctx.exception.code, 2)

    def test_malformed_api_version_exits_2(self):
        with mock.patch.object(probe.shutil, "which", return_value="/usr/bin/sf"), \
                mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as ctx:
            probe.main(["--target-org", ORG, "--username", USER, "--query", SOQL,
                        "--api-version", "v67.0"])
        self.assertEqual(ctx.exception.code, 2)

    def test_result_names_the_target_org(self):
        code, out, _ = run_main(["--target-org", ORG, "--username", USER, "--query", SOQL,
                                 "--api-version", "67.0"], FakeSf())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["targetOrg"], ORG)

    def test_a_skill_under_another_project_does_not_take_its_version(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sfdx-project.json").write_text('{"sourceApiVersion": "12.0"}')
            other = root / "node_modules" / "pkg" / "skills" / "x" / "scripts"
            other.mkdir(parents=True)
            self.assertIsNone(probe.repo_api_version(other))
            clone = root / "skills" / "x" / "scripts"
            clone.mkdir(parents=True)
            self.assertEqual(probe.repo_api_version(clone), "12.0")

    def test_no_sf_is_a_usage_error(self):
        with mock.patch.object(probe.shutil, "which", return_value=None), \
                mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(probe.main(["--target-org", ORG, "--username", USER, "--query", SOQL]), 2)


class ParseTest(unittest.TestCase):
    def test_result_is_read_from_the_assertion_message(self):
        out = probe.parse_result(failed_run(
            'System.AssertException: Assertion Failed: RUNAS_PROBE_RESULT {"userModeRows": 0}'))
        self.assertEqual(out, {"userModeRows": 0})

    def test_a_probe_that_failed_early_reports_its_own_error(self):
        with self.assertRaisesRegex(probe.ProbeError, "List has no rows"):
            probe.parse_result(failed_run("System.QueryException: List has no rows for assignment"))
        with self.assertRaisesRegex(probe.ProbeError, "no result"):
            probe.parse_result({"status": 1, "result": {}})

    def test_set_pairs(self):
        self.assertEqual(probe.parse_sets(["Status=Draft", "Name=a=b"]), {"Status": "Draft", "Name": "a=b"})
        with self.assertRaises(ValueError):
            probe.parse_sets(["Status"])


class MainTest(unittest.TestCase):
    def test_creates_runs_deletes_and_prints_the_result(self):
        fake = FakeSf()
        code, out, _ = run_main(["--target-org", ORG, "--username", USER, "--query", SOQL], fake)
        self.assertEqual(code, 0)
        self.assertEqual([c[0][1] for c in fake.calls], ["api", "apex", "data"])
        payload = json.loads(fake.calls[0][1])
        self.assertTrue(payload["Name"].startswith("TmpRunAsProbe_"))
        self.assertIn(probe.apex_str(USER), payload["Body"])
        result = json.loads(out)
        self.assertEqual((result["userModeRows"], result["systemModeRows"]), (1, 2))
        self.assertFalse(result["classKept"])

    def test_keep_class_skips_the_delete(self):
        fake = FakeSf()
        code, out, _ = run_main(["--target-org", ORG, "--username", USER, "--query", SOQL, "--keep-class"], fake)
        self.assertEqual(code, 0)
        self.assertEqual([c[0][1] for c in fake.calls], ["api", "apex"])
        self.assertTrue(json.loads(out)["classKept"])

    def test_class_is_deleted_when_the_probe_fails(self):
        fake = FakeSf(run=done(failed_run("System.QueryException: bad query"), 100))
        code, _, err = run_main(["--target-org", ORG, "--username", USER, "--query", SOQL], fake)
        self.assertEqual(code, 1)
        self.assertIn("bad query", err)
        self.assertEqual(fake.calls[-1][0][1:4], ["data", "delete", "record"])

    def test_compile_error_reports_the_body_not_the_headers(self):
        fake = FakeSf(create=done({"status": 1, "result": {
            "statusCode": 400, "headers": {"set-cookie": ["BrowserId=SECRETCOOKIE"]},
            "body": [{"message": "Unexpected token", "errorCode": "INVALID_FIELD_FOR_INSERT_UPDATE"}]}}, 1))
        code, _, err = run_main(["--target-org", ORG, "--username", USER, "--query", SOQL], fake)
        self.assertEqual(code, 1)
        self.assertIn("Unexpected token", err)
        self.assertNotIn("SECRETCOOKIE", err)
        self.assertEqual(len(fake.calls), 1)  # nothing created, nothing to delete

    def test_sf_failing_before_any_http_call_reports_its_message(self):
        # An unknown or expired --target-org: sf --json carries no result, only a message.
        fake = FakeSf(create=done({"status": 1, "name": "NoOrgFound",
                                   "message": "No authorization information found for bad-alias."}, 1))
        code, _, err = run_main(["--target-org", "bad-alias", "--username", USER, "--query", SOQL], fake)
        self.assertEqual(code, 2)
        self.assertIn("No authorization information found for bad-alias.", err)
        self.assertNotIn("{}", err)
        self.assertEqual(len(fake.calls), 1)

    def test_usage_errors(self):
        for argv in (["--username", USER, "--query", SOQL],
                     ["--target-org", ORG, "--username", USER],
                     ["--target-org", ORG, "--username", USER, "--insert", "Contract", "--dml", "update"],
                     ["--target-org", ORG, "--username", USER, "--query", SOQL, "--set", "A=b"],
                     ["--target-org", ORG, "--username", USER, "--insert", "Contract", "--set", "A"]):
            with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
                probe.main(argv)
            self.assertEqual(ctx.exception.code, 2, argv)


if __name__ == "__main__":
    unittest.main(verbosity=1)
