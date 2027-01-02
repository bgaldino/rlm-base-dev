"""Offline tests for the read-only org-truth probe in
skills/implementation-planning/scripts/org_truth.py.

The probe must never write to an org and must report an unreadable section as
unreadable, not as zero. Stdlib only. Run with: python tests/skills/implementation-planning/test_org_truth.py
"""
import contextlib
import importlib.util
import io
import json
import subprocess
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "_org_truth", REPO / "skills" / "implementation-planning" / "scripts" / "org_truth.py")
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


class ReadOnlyGuard(unittest.TestCase):
    def test_query_allowed(self):
        mod.check_read_only(["data", "query", "-q", "SELECT Id FROM Product2", "--target-org", "x"])

    def test_get_allowed(self):
        mod.check_read_only(["api", "request", "rest", "/services/data", "--target-org", "x"])

    def test_post_refused(self):
        with self.assertRaises(mod.ReadOnlyViolation):
            mod.check_read_only(["api", "request", "rest", "/x", "--target-org", "x", "--method", "POST"])

    def test_get_with_body_refused(self):
        with self.assertRaises(mod.ReadOnlyViolation):
            mod.check_read_only(["api", "request", "rest", "/x", "--target-org", "x", "--body", "{}"])

    def test_write_commands_refused(self):
        for cmd in (["data", "update", "record"], ["project", "deploy", "start"], ["apex", "run"], ["data", "delete", "record"]):
            with self.assertRaises(mod.ReadOnlyViolation, msg=cmd):
                mod.check_read_only(cmd)

    def test_flag_variants_refused(self):
        base = ["api", "request", "rest", "/x", "--target-org", "x"]
        for extra in (["--method"], ["--method=POST"], ["--method", "DELETE"], ["-X"], ["-XPOST"], ["-X", "PATCH"],
                      ["--body=x"], ["-b", "{}"], ["--file", "f.json"], ["--file=f.json"], ["-f", "req.json"],
                      ["-H", "X-HTTP-Method-Override:DELETE"], ["--header=X-HTTP-Method-Override:DELETE"],
                      ["-S", "out.json"], ["--stream-to-file", "out.json"], ["--unknown-flag"], ["/second/path"]):
            with self.assertRaises(mod.ReadOnlyViolation, msg=extra):
                mod.check_read_only(base + extra)

    def test_query_unknown_flags_refused(self):
        base = ["data", "query", "-q", "SELECT Id FROM X", "--target-org", "x", "--json"]
        for extra in (["-f", "q.soql"], ["--file", "q.soql"], ["--output-file", "o.csv"], ["--all-rows"], ["--bulk"], ["--json"]):
            with self.assertRaises(mod.ReadOnlyViolation, msg=extra):
                mod.check_read_only(base + extra)

    def test_incomplete_shapes_refused(self):
        for args in (["data", "query", "--target-org", "x"], ["data", "query", "-q", "SELECT Id FROM X"],
                     ["api", "request", "rest", "--target-org", "x"], ["api", "request", "rest", "/x"]):
            with self.assertRaises(mod.ReadOnlyViolation, msg=args):
                mod.check_read_only(args)

    def test_exact_shapes_allowed(self):
        mod.check_read_only(["data", "query", "-q", "SELECT Id FROM X", "--target-org", "x", "--json", "--use-tooling-api"])
        mod.check_read_only(["api", "request", "rest", "/services/data", "--target-org", "x"])

    def test_target_org_value_must_not_be_a_flag(self):
        for args in (["data", "query", "-q", "SELECT Id FROM X", "--target-org", "--use-tooling-api"],
                     ["data", "query", "-q", "SELECT Id FROM X", "--target-org"]):
            with self.assertRaises(mod.ReadOnlyViolation, msg=args):
                mod.check_read_only(args)

    def test_main_refuses_flag_like_org(self):
        with unittest.mock.patch.object(mod.subprocess, "run") as run:
            for argv in (["--target-org", "--method"], ["--target-org=--method"]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                    mod.main(argv)
                self.assertEqual(cm.exception.code, 2)
        run.assert_not_called()


def _rows(*records, total=None, done=True):
    """A complete sf query result."""
    return {"records": list(records), "totalSize": len(records) if total is None else total, "done": done}


def _completed(stdout="{}", stderr="", returncode=0):
    return subprocess.CompletedProcess(["sf"], returncode, stdout, stderr)


class SubprocessBoundary(unittest.TestCase):
    """The guard is tested at subprocess.run, so deleting check_read_only from sf_json fails here."""

    def test_disallowed_shape_never_reaches_subprocess(self):
        with unittest.mock.patch.object(mod.subprocess, "run", return_value=_completed('{"status":0,"result":{}}')) as run:
            for args in (["data", "delete", "record"], ["api", "request", "rest", "/x", "--method", "POST"],
                         ["api", "request", "rest", "/x", "-XPUT"]):
                with self.assertRaises(mod.ReadOnlyViolation):
                    mod.sf_json(args)
        run.assert_not_called()

    def test_every_section_sends_only_read_argv(self):
        argvs = []

        def fake_run(argv, **kwargs):
            argvs.append(argv)
            self.assertIn("timeout", kwargs)
            if argv[1] == "data":
                rec = {"attributes": {}, "n": 1, "Status": "Active", "UsageType": "X", "DeveloperName": "D",
                       "ApiName": "A", "Name": "N", "TotalLicenses": 1, "UsedLicenses": 0,
                       "VersionNumber": 1, "Rank": 1, "Active": True,
                       "ExpressionSet": {"attributes": {}, "ApiName": "S", "UsageType": "X"}}
                return _completed(json.dumps({"status": 0, "result": _rows(rec)}))
            if argv[4] == "/services/data":
                return _completed(json.dumps([{"version": "68.0"}]))
            return _completed(json.dumps({"snapshots": []}))

        with unittest.mock.patch.object(mod.subprocess, "run", fake_run):
            report = mod.collect("org")
        self.assertEqual(set(report), set(mod.SECTIONS))
        self.assertFalse(any("unreadable" in v for v in report.values()), report)
        self.assertTrue(argvs)
        for argv in argvs:
            self.assertEqual(argv[0], "sf")
            self.assertIn(tuple(argv[1:3]) if argv[1] == "data" else tuple(argv[1:4]),
                          (("data", "query"), ("api", "request", "rest")))

    def test_nonzero_return_code_raises(self):
        out = json.dumps({"status": 1, "message": "No authorization found"})
        with unittest.mock.patch.object(mod.subprocess, "run", return_value=_completed(out, returncode=1)):
            with self.assertRaisesRegex(RuntimeError, "No authorization"):
                mod.sf_json(["data", "query", "-q", "SELECT Id FROM X", "--target-org", "x"])
        with unittest.mock.patch.object(mod.subprocess, "run", return_value=_completed("", "boom", returncode=1)):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                mod.sf_json(["api", "request", "rest", "/x", "--target-org", "x"])

    def test_rest_error_body_raises_and_section_is_unreadable(self):
        body = json.dumps([{"errorCode": "NOT_FOUND", "message": "no such resource"}])

        def fake_run(argv, **kwargs):
            if argv[4] == "/services/data":
                return _completed(json.dumps([{"version": "68.0"}]))
            return _completed(body)

        with unittest.mock.patch.object(mod.subprocess, "run", fake_run):
            with self.assertRaisesRegex(RuntimeError, "NOT_FOUND"):
                mod.sf_json(["api", "request", "rest", "/x", "--target-org", "x"])
            report = mod.collect("org", only={"search-index"})
        self.assertIn("NOT_FOUND", report["search-index"]["unreadable"])

    def test_timeout_is_runtime_error(self):
        with unittest.mock.patch.object(mod.subprocess, "run", side_effect=subprocess.TimeoutExpired("sf", 1)):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                mod.sf_json(["data", "query", "-q", "SELECT Id FROM X", "--target-org", "x"])
            report = mod.collect("org", only={"catalogs"})
        self.assertIn("timed out", report["catalogs"]["unreadable"])

    def test_sf_not_installed_is_runtime_error(self):
        with unittest.mock.patch.object(mod.subprocess, "run", side_effect=FileNotFoundError("sf")):
            with self.assertRaisesRegex(RuntimeError, "could not be run"):
                mod.sf_json(["data", "query", "-q", "SELECT Id FROM X", "--target-org", "x"])
            self.assertEqual(mod.main(["--target-org", "x"]), 2)


class Unreadable(unittest.TestCase):
    def test_only_org_runs_only_org(self):
        calls = []

        def fake(args):
            calls.append(args)
            return _rows({"Name": "N"}) if args[0] == "data" else [{"version": "68.0"}]
        with unittest.mock.patch.object(mod, "sf_json", fake):
            self.assertEqual(mod.main(["--target-org", "x", "--only", "org"]), 0)
            self.assertEqual(set(mod.collect("x", only=set())), set())
        self.assertEqual(len(calls), 2, calls)

    def test_org_section_reads_id_so_same_named_orgs_differ(self):
        queries = []

        def fake(args):
            queries.append(" ".join(args))
            if args[0] == "api":
                return [{"version": "68.0"}]
            return _rows({"Id": "00DXX0000000001", "Name": "N"})
        with unittest.mock.patch.object(mod, "sf_json", fake):
            row = mod.sec_org("x")
        self.assertEqual(row["Id"], "00DXX0000000001")
        self.assertTrue(any("SELECT Id, Name" in q and "FROM Organization" in q for q in queries), queries)

    def test_read_only_violation_is_not_swallowed(self):
        def bad(org):
            mod.sf_json(["data", "delete", "record"])
        with unittest.mock.patch.object(mod.subprocess, "run") as run:
            with self.assertRaises(mod.ReadOnlyViolation):
                mod.collect("x", sections={"bad": bad})
            with unittest.mock.patch.dict(mod.SECTIONS, {"org": bad}):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(mod.main(["--target-org", "x"]), 3)
                self.assertIn("read-only guard refused", err.getvalue())
        run.assert_not_called()

    def test_stderr_notices_are_dropped_from_failure_text(self):
        stderr = "Warning: @salesforce/cli update available from 2.1 to 2.2\n\x1b[31m\u203a   Error: no org\x1b[0m\n"
        with unittest.mock.patch.object(mod.subprocess, "run", return_value=_completed("", stderr, returncode=1)):
            with self.assertRaises(RuntimeError) as cm:
                mod.sf_json(["api", "request", "rest", "/x", "--target-org", "x"])
        self.assertEqual(str(cm.exception), "Error: no org")

    def test_only_filters_report_but_org_is_probed(self):
        calls = []

        def fake(args):
            calls.append(" ".join(args))
            if args[0] == "api":
                return [{"version": "68.0"}]
            return _rows({"Name": "N", "n": 3})
        out = io.StringIO()
        with unittest.mock.patch.object(mod, "sf_json", fake), contextlib.redirect_stdout(out):
            self.assertEqual(mod.main(["--target-org", "x", "--only", "catalogs", "--json"]), 0)
        report = json.loads(out.getvalue())
        self.assertEqual(set(report), {"catalogs"})
        self.assertTrue(any("FROM Organization" in c for c in calls), calls)
        self.assertFalse(any("PermissionSetLicense" in c or "ExpressionSet" in c or "McpServer" in c for c in calls), calls)

    def test_failure_is_unreadable_not_zero(self):
        def boom(args):
            raise RuntimeError("No such column")
        with unittest.mock.patch.object(mod, "sf_json", boom):
            report = mod.collect("org", only={"catalogs"})
        self.assertEqual(report["catalogs"], {"unreadable": "No such column"})
        self.assertIn("- unreadable: No such column", mod.render(report))

    def test_one_section_failing_leaves_others(self):
        def partial(args):
            if "ProductCatalog" in " ".join(args):
                raise RuntimeError("denied")
            return _rows({"n": 2, "Status": "Active"})
        with unittest.mock.patch.object(mod, "sf_json", partial):
            report = mod.collect("org", only={"catalogs", "decision-tables"})
        self.assertIn("unreadable", report["catalogs"])
        self.assertEqual(report["decision-tables"]["decisionTablesByStatus"], {"Active": 2})

    def test_only_names_are_stripped(self):
        seen = []

        def fake(args):
            seen.append(" ".join(args))
            return [{"version": "68.0"}] if args[0] == "api" else _rows({"Name": "N", "n": 1})
        out = io.StringIO()
        with unittest.mock.patch.object(mod, "sf_json", fake), contextlib.redirect_stdout(out):
            self.assertEqual(mod.main(["--target-org", "x", "--only", " org , catalogs ", "--json"]), 0)
        self.assertEqual(set(json.loads(out.getvalue())), {"org", "catalogs"})

    def test_empty_only_is_refused(self):
        for value in ("", " ", ",", " , "):
            with unittest.mock.patch.object(mod.subprocess, "run") as run:
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                    mod.main(["--target-org", "x", "--only", value])
            self.assertEqual(cm.exception.code, 2, value)
            run.assert_not_called()

    def test_help_prints_the_whole_docstring_and_runs_nothing(self):
        out = io.StringIO()
        with unittest.mock.patch.object(mod.subprocess, "run") as run:
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
                mod.main(["--help"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn(mod.__doc__.strip(), out.getvalue())
        run.assert_not_called()

    def test_any_exception_in_a_section_is_unreadable(self):
        def boom(args):
            raise AttributeError("'list' object has no attribute 'get'")
        with unittest.mock.patch.object(mod, "sf_json", boom):
            report = mod.collect("org", only={"catalogs"})
        self.assertIn("unreadable", report["catalogs"])

    def test_unreachable_org_exits_2_even_with_only(self):
        def boom(args):
            raise RuntimeError("no org")
        with unittest.mock.patch.object(mod, "sf_json", boom):
            self.assertEqual(mod.main(["--target-org", "x", "--only", "catalogs"]), 2)

    def test_unreachable_org_exits_2(self):
        def boom(args):
            raise RuntimeError("no org")
        with unittest.mock.patch.object(mod, "sf_json", boom):
            self.assertEqual(mod.main(["--target-org", "x"]), 2)


class Filtering(unittest.TestCase):
    def test_core_licenses_are_kept(self):
        names = ["BREDesigner", "BRERuntime", "IndustriesConfiguratorPsl", "ProductCatalogManagementAdministratorPsl",
                 "ProductDiscoveryUserPsl", "RevLifecycleMgmtBillingPsl"]
        rows = [{"DeveloperName": n, "TotalLicenses": 10, "UsedLicenses": 1} for n in names]
        rows.append({"DeveloperName": "UnlicensedPsl", "TotalLicenses": 0, "UsedLicenses": 0})
        with unittest.mock.patch.object(mod, "query", lambda *a, **k: rows):
            out = mod.sec_licenses("org")
        self.assertEqual([r["DeveloperName"] for r in out["permissionSetLicenses"]], names)

    def _snapshots(self, response):
        return unittest.mock.patch.object(
            mod, "get", lambda org, path: [{"version": "68.0"}] if path == "/services/data" else response)

    def test_search_index_last_completed(self):
        resp = {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [
            {"indexBuildStatus": "COMPLETED", "completionTime": "2026-12-18T22:48:30.000Z"},
            {"indexBuildStatus": "IN_PROGRESS", "completionTime": None}]}]}]}
        with self._snapshots(resp):
            out = mod.sec_search_index("org")
        self.assertEqual(out["lastCompletedBuild"], "2026-12-18T22:48:30.000Z")
        self.assertEqual((out["snapshots"], out["activeSnapshots"]), (1, 1))

    def test_completed_build_on_inactive_snapshot_is_counted(self):
        resp = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [
                {"indexBuildStatus": "COMPLETED", "completionTime": "2026-12-18T22:48:30.000Z"}]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [
                {"indexBuildStatus": "COMPLETED", "completionTime": "2026-12-18T22:58:30.000Z"}]}]},
            {"activationStatus": "EXPIRED", "snapshotIndexes": [{"indexLogs": [
                {"indexBuildStatus": "COMPLETED", "completionTime": "2026-12-19T01:00:00.000Z"}]}]}]}
        with self._snapshots(resp):
            out = mod.sec_search_index("org")
        self.assertEqual(out["lastCompletedBuild"], "2026-12-18T22:58:30.000Z")
        self.assertEqual((out["snapshots"], out["activeSnapshots"]), (3, 1))

    def test_mixed_time_formats_pick_the_latest_by_time(self):
        # As strings a sorts after b ("11" > "10"), but a is 09:00Z and b is 10:00Z.
        a, b = "2026-12-18T11:00:00.000+0200", "2026-12-18T10:00:00.000Z"
        self.assertGreater(a, b)
        resp = {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [
            {"indexBuildStatus": "COMPLETED", "completionTime": a},
            {"indexBuildStatus": "COMPLETED", "completionTime": b}]}]}]}
        with self._snapshots(resp):
            self.assertEqual(mod.sec_search_index("org")["lastCompletedBuild"], b)

    def test_unparseable_build_time_raises(self):
        resp = {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [
            {"indexBuildStatus": "COMPLETED", "completionTime": "yesterday"}]}]}]}
        with self._snapshots(resp):
            with self.assertRaisesRegex(RuntimeError, "unreadable build time"):
                mod.sec_search_index("org")

    def test_errors_array_with_a_snapshots_list_is_unreadable(self):
        for errors in ([{"message": "boom"}], ["boom"]):
            with self._snapshots({"snapshots": [], "errors": errors, "statusCode": 500}):
                with self.assertRaisesRegex(RuntimeError, "errors"):
                    mod.sec_search_index("org")
        with self._snapshots({"snapshots": [], "errors": [], "statusCode": 200}):
            self.assertEqual(mod.sec_search_index("org")["snapshots"], 0)

    def test_malformed_snapshot_fields_are_unreadable(self):
        log = {"indexBuildStatus": "COMPLETED", "completionTime": "2026-12-18T10:00:00.000Z"}
        good = {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log]}]}
        bad = [
            {"snapshots": [{"snapshotIndexes": [{"indexLogs": [log]}]}]},                      # no activationStatus
            {"snapshots": [{"activationStatus": None, "snapshotIndexes": []}]},
            {"snapshots": ["x"]},
            {"snapshots": [{"activationStatus": "ACTIVE"}]},                                   # no snapshotIndexes
            {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": None}]},
            {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{}]}]},          # no indexLogs
            {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": "x"}]}]},
            {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": ["x"]}]}]},
            {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [
                {"indexBuildStatus": "COMPLETED", "completionTime": None}]}]}]},               # completed, no time
            {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [
                {"completionTime": "2026-12-18T10:00:00.000Z"}]}]}]},                          # no build status
        ]
        for response in bad:
            with self._snapshots(response):
                with self.assertRaises(RuntimeError, msg=response):
                    mod.sec_search_index("org")
        with self._snapshots({"snapshots": [good, {"activationStatus": "NONE", "snapshotIndexes": []},
                                            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": []}]}]}):
            self.assertEqual(mod.sec_search_index("org")["lastCompletedBuild"], log["completionTime"])

    def test_search_index_requests_the_documented_log_count_and_flags_a_capped_history(self):
        paths = []

        def get(org, path):
            paths.append(path)
            if path == "/services/data":
                return [{"version": "68.0"}]
            logs = [{"indexBuildStatus": "FAILED", "completionTime": "2026-12-18T10:00:00.000Z"}] * mod.INDEX_LOGS_REQUESTED
            return {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": logs}]}]}
        with unittest.mock.patch.object(mod, "get", get):
            out = mod.sec_search_index("org")
        self.assertTrue(paths[-1].endswith("?numberOfIndexLogs=100"), paths)
        self.assertIs(out["indexLogsCapped"], True)
        self.assertIsNone(out["lastCompletedBuild"])
        self.assertIn("older builds are not visible", out["note"])
        mod.check_read_only(["api", "request", "rest", paths[-1], "--target-org", "x"])

    def test_uncapped_history_is_not_flagged(self):
        resp = {"snapshots": [{"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [
            {"indexBuildStatus": "COMPLETED", "completionTime": "2026-12-18T10:00:00.000Z"}]}]}]}
        with self._snapshots(resp):
            out = mod.sec_search_index("org")
        self.assertEqual((out["indexLogsReturned"], out["indexLogsCapped"]), (1, False))
        self.assertNotIn("not visible", out["note"])

    def test_active_versions_carry_parent_and_usage_type(self):
        rows = [{"ExpressionSet": {"ApiName": "SetA", "UsageType": "DefaultPricing"}, "ApiName": "SetA_V1",
                 "VersionNumber": 1, "Rank": 2},
                {"ExpressionSet": {"ApiName": "SetB", "UsageType": "Constraint"}, "ApiName": "SetB_V1",
                 "VersionNumber": 1, "Rank": None}]
        calls = iter([[{"UsageType": "DefaultPricing", "n": 1}, {"UsageType": "Constraint", "n": 1}], rows])
        with unittest.mock.patch.object(mod, "query", lambda *a, **k: next(calls)):
            out = mod.sec_procedures("org")
        self.assertEqual(out["activeVersions"][0], {"expressionSet": "SetA", "usageType": "DefaultPricing",
                                                    "ApiName": "SetA_V1", "VersionNumber": 1, "Rank": 2})
        self.assertEqual(out["activeVersions"][1]["usageType"], "Constraint")

    def test_active_version_without_parent_is_unreadable(self):
        for parent in (None, {}, {"ApiName": "SetA"}):
            row = {"ExpressionSet": parent, "ApiName": "SetA_V1", "VersionNumber": 1, "Rank": 1}
            calls = iter([[{"UsageType": "DefaultPricing", "n": 1}], [row]])
            with unittest.mock.patch.object(mod, "query", lambda *a, **k: next(calls)):
                with self.assertRaisesRegex(RuntimeError, "no parent expression set"):
                    mod.sec_procedures("org")

    def test_sf_json_error_shapes(self):
        cases = {"status != 0 with a result": ({"status": 1, "message": "denied", "result": {}}, "denied"),
                 "name and message without a result": ({"name": "Err", "message": "bad thing"}, "bad thing")}
        for label, (body, text) in cases.items():
            with unittest.mock.patch.object(mod.subprocess, "run", return_value=_completed(json.dumps(body))):
                with self.assertRaisesRegex(RuntimeError, text, msg=label):
                    mod.sf_json(["api", "request", "rest", "/x", "--target-org", "x"])
        with unittest.mock.patch.object(mod.subprocess, "run", return_value=_completed(json.dumps({"status": 0, "result": {"a": 1}}))):
            self.assertEqual(mod.sf_json(["api", "request", "rest", "/x", "--target-org", "x"]), {"a": 1})

    def test_empty_target_org_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            mod.main(["--target-org", ""])
        self.assertEqual(cm.exception.code, 2)

    def test_mcp_uses_tooling_api_and_strips_attributes(self):
        argvs = []

        def fake_run(argv, **kwargs):
            argvs.append(argv)
            return _completed(json.dumps({"status": 0, "result": _rows({"attributes": {"type": "X"}, "DeveloperName": "S", "Active": True})}))
        with unittest.mock.patch.object(mod.subprocess, "run", fake_run):
            out = mod.sec_mcp("org")
        self.assertTrue(all("--use-tooling-api" in a for a in argvs), argvs)
        self.assertEqual(out["accessRows"], [{"DeveloperName": "S", "Active": True}])

    def test_licenses_query_has_no_name_filter(self):
        seen = []
        with unittest.mock.patch.object(mod, "query", lambda org, soql, **k: seen.append(soql) or []):
            mod.sec_licenses("org")
        self.assertNotIn("WHERE", seen[0].upper())

    def test_non_numeric_catalog_count_is_unreadable(self):
        with unittest.mock.patch.object(mod, "sf_json", lambda args: _rows({"n": None})):
            self.assertIn("unreadable", mod.collect("org", only={"catalogs"})["catalogs"])

    def test_null_counts_are_unreadable(self):
        bad = {"licenses": [{"DeveloperName": "L", "TotalLicenses": None, "UsedLicenses": 0}],
               "procedures": [{"UsageType": "X", "n": None}],
               "decision-tables": [{"Status": "Active", "n": None}],
               "decision-tables-key": [{"Status": None, "n": 1}]}
        parent = {"ExpressionSet": {"ApiName": "S", "UsageType": "X"}, "ApiName": "V", "VersionNumber": 1, "Rank": 1}
        calls = iter([bad["procedures"], [parent]])
        with unittest.mock.patch.object(mod, "query", lambda *a, **k: next(calls)):
            self.assertIn("unreadable", mod.collect("org", only={"procedures"})["procedures"])
        for sec, rows in (("licenses", bad["licenses"]),
                          ("decision-tables", bad["decision-tables"]), ("decision-tables", bad["decision-tables-key"])):
            with unittest.mock.patch.object(mod, "query", lambda *a, **k: rows):
                self.assertIn("unreadable", mod.collect("org", only={sec})[sec], sec)

    def test_expired_snapshot_logs_are_not_counted_or_capped(self):
        logs = [{"indexBuildStatus": "COMPLETED", "completionTime": "2026-12-18T10:00:00.000Z"}] * 100
        resp = {"errors": [], "snapshots": [{"activationStatus": "EXPIRED", "snapshotIndexes": [{"indexLogs": logs}]}]}
        with unittest.mock.patch.object(mod, "latest_api_version", lambda org: "68.0"), \
             unittest.mock.patch.object(mod, "sf_json", lambda args: resp):
            out = mod.sec_search_index("org")
        self.assertEqual((out["indexLogsReturned"], out["indexLogsCapped"], out["lastCompletedBuild"]), (0, False, None))

    def test_expired_snapshot_with_no_index_list_is_tolerated(self):
        resp = {"errors": [], "snapshots": [{"activationStatus": "EXPIRED", "snapshotIndexes": None}]}
        with unittest.mock.patch.object(mod, "latest_api_version", lambda org: "68.0"), \
             unittest.mock.patch.object(mod, "sf_json", lambda args: resp):
            self.assertEqual(mod.sec_search_index("org")["snapshots"], 1)

    def test_version_list_failure_does_not_suppress_other_sections(self):
        def fake(args):
            if args[0] == "api":
                raise RuntimeError("services/data failed")
            return _rows({"Name": "N", "n": 3})
        out = io.StringIO()
        with unittest.mock.patch.object(mod, "sf_json", fake), contextlib.redirect_stdout(out):
            self.assertEqual(mod.main(["--target-org", "x", "--only", "catalogs,org", "--json"]), 0)
        report = json.loads(out.getvalue())
        self.assertIsNone(report["org"]["latestApiVersion"])
        self.assertIn("services/data failed", report["org"]["latestApiVersionUnreadable"])
        self.assertEqual(report["catalogs"]["catalogs"], 3)
        self.assertNotIn("unreadable", report["org"])

    def test_a_second_org_is_refused_before_any_call(self):
        calls = []
        for first in (["--target-org", "one"], ["--target-org=one"], ["--targ", "one"]):
            for second in (["--target-org", "two"], ["--target-org=two"], ["--target", "two"], ["--target-org", "one"]):
                err = io.StringIO()
                with unittest.mock.patch.object(mod.subprocess, "run", calls.append), contextlib.redirect_stderr(err), \
                     self.assertRaises(SystemExit, msg=first + second) as stop:
                    mod.main(first + second)
                self.assertEqual(stop.exception.code, 2)
                self.assertIn("--target-org is given more than once; give it once", err.getvalue())
        self.assertEqual(calls, [])

    def test_a_blank_org_is_refused_before_any_call(self):
        calls = []
        blank = "--target-org is blank, as an unset shell variable gives; name an org"
        for args, message in ((["--target-org", ""], blank), (["--target-org", "  "], blank), (["--target-org="], blank), (["--targ="], blank),
                              (["--target-org", "", "--target-org", "two"], blank),
                              (["--target-org", "one", "--target-org", ""], "--target-org is given more than once; give it once")):
            err = io.StringIO()
            with unittest.mock.patch.object(mod.subprocess, "run", calls.append), contextlib.redirect_stderr(err), \
                 self.assertRaises(SystemExit, msg=args) as stop:
                mod.main(args)
            self.assertEqual(stop.exception.code, 2)
            self.assertIn(message, err.getvalue(), args)
        self.assertEqual(calls, [])

    def test_one_org_is_read_in_every_spelling(self):
        for args in (["--target-org", "one"], ["--target-org=one"], ["--targ", "one"]):
            asked = []
            with unittest.mock.patch.object(mod, "collect", lambda org, *a, **k: asked.append(org) or {"org": {}}), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(mod.main(args + ["--only", "org"]), 0)
            self.assertEqual(set(asked), {"one"}, args)

    def test_a_second_run_in_the_same_process_takes_its_own_org(self):
        for org in ("one", "two"):
            asked = []
            with unittest.mock.patch.object(mod, "collect", lambda org, *a, **k: asked.append(org) or {"org": {}}), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(mod.main(["--target-org", org, "--only", "org"]), 0)
            self.assertEqual(set(asked), {org})

    def test_empty_snapshots_list_is_zero_but_malformed_responses_raise(self):
        with self._snapshots({"snapshots": []}):
            self.assertEqual(mod.sec_search_index("org")["snapshots"], 0)
        for bad in ({}, {"errorCode": "NOT_FOUND", "message": "x"}, {"snapshots": None}, {"snapshots": {}}, [], "x"):
            with self._snapshots(bad):
                with self.assertRaises(RuntimeError, msg=bad):
                    mod.sec_search_index("org")

    def test_malformed_version_list_raises(self):
        for bad in ([], {}, [{}], [{"nope": 1}]):
            with unittest.mock.patch.object(mod, "get", lambda org, path, bad=bad: bad):
                with self.assertRaises(RuntimeError, msg=bad):
                    mod.latest_api_version("org")

    def test_truncated_or_malformed_query_results_raise(self):
        for bad in (_rows({"n": 1}, total=5), _rows({"n": 1}, done=False), {"records": [{"n": 1}]},
                    {"totalSize": 0, "done": True}, [], {"records": None, "totalSize": 0, "done": True}):
            with unittest.mock.patch.object(mod, "sf_json", lambda args, bad=bad: bad):
                with self.assertRaises(RuntimeError, msg=bad):
                    mod.query("org", "SELECT Id FROM X")

    def test_truncated_query_makes_section_unreadable(self):
        with unittest.mock.patch.object(mod, "sf_json", lambda args: _rows({"n": 1}, total=9)):
            report = mod.collect("org", only={"catalogs"})
        self.assertIn("incomplete", report["catalogs"]["unreadable"])


if __name__ == "__main__":
    unittest.main()
