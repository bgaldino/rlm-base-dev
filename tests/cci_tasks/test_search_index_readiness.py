"""Offline fixtures for the search index verdict in tasks/rlm_rebuild_search_index.py.

The cases that matter are the two the index status field gets wrong or can't see:
- a build that completed while ``lastBuildStatus`` still says IN_PROGRESS (measured on a
  264 org);
- a completed build that predates the org, which is what a Trialforce-spun org inherits
  from its template.
The rebuild task also saves the server time of its request in the org config, for
wait_for_org_readiness to bound its index check to builds after it (todo 545).
Stdlib only. Run with: python tests/cci_tasks/test_search_index_readiness.py
"""
import importlib.util
import sys
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))  # the module imports tasks.soql_utils
_spec = importlib.util.spec_from_file_location("_rebuild_search_index", REPO / "tasks" / "rlm_rebuild_search_index.py")
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

ORG_CREATED = "2026-10-16T03:20:32.000+0000"


def snapshots(*logs, status="ACTIVE", last_build="IN_PROGRESS"):
    """A snapshots response with one snapshot holding one index with these logs."""
    return {"snapshots": [{
        "activationStatus": status,
        "snapshotIndexes": [{"lastBuildStatus": last_build, "indexLogs": list(logs)}],
    }]}


def log(status, completed, build="FULL", message=None):
    return {"indexBuildStatus": status, "completionTime": completed, "indexBuildType": build, "message": message}


class IndexReadiness(unittest.TestCase):

    def verdict(self, response, created=ORG_CREATED):
        return mod.index_readiness(response, created)[0]

    def test_completed_after_creation_is_ready_whatever_last_build_status_says(self):
        # The live shape: one completed full build, status field still IN_PROGRESS.
        response = snapshots(log("COMPLETED", "2026-10-27T22:18:30.000Z"), last_build="IN_PROGRESS")
        self.assertEqual(self.verdict(response), mod.READY)

    def test_completed_before_creation_is_not_built_here(self):
        response = snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z"), last_build="COMPLETED")
        self.assertEqual(self.verdict(response), mod.NOT_BUILT_HERE)

    def test_inherited_build_plus_one_built_here_is_ready(self):
        response = snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z"),
                             log("COMPLETED", "2026-10-20T10:00:00.000Z"))
        self.assertEqual(self.verdict(response), mod.READY)

    def test_running_with_no_completed_build_here_is_building(self):
        response = snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z"), log("IN_PROGRESS", None))
        self.assertEqual(self.verdict(response), mod.BUILDING)

    def test_latest_failure_with_nothing_built_here_is_failed(self):
        response = snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z"),
                             log("FAILED", "2026-10-20T10:00:00.000Z", message="Catalog unavailable"))
        verdict, detail = mod.index_readiness(response, ORG_CREATED)
        self.assertEqual(verdict, mod.FAILED)
        self.assertIn("Catalog unavailable", detail)

    def test_no_active_snapshot_is_no_index(self):
        response = snapshots(log("COMPLETED", "2026-10-27T22:18:30.000Z"), status="EXPIRED")
        self.assertEqual(self.verdict(response), mod.NO_INDEX)
        self.assertEqual(self.verdict({"snapshots": []}), mod.NO_INDEX)
        self.assertEqual(self.verdict(None), mod.NO_INDEX)

    def test_both_timestamp_offsets_parse_to_the_same_instant(self):
        # The snapshots API writes Z; Organization.CreatedDate writes +0000.
        self.assertEqual(mod._parse_time("2026-10-16T03:20:32.000Z"), mod._parse_time(ORG_CREATED))

    def test_a_build_finishing_the_same_instant_as_creation_is_not_after_it(self):
        response = snapshots(log("COMPLETED", "2026-10-16T03:20:32.000Z"))
        self.assertEqual(self.verdict(response), mod.NOT_BUILT_HERE)

    def test_rebuild_in_flight_on_a_built_org_stays_ready(self):
        # Measured shape mid-rebuild: the active snapshot's new log is IN_PROGRESS, no time.
        response = snapshots(log("IN_PROGRESS", None), log("COMPLETED", "2026-10-27T22:18:30.000Z"))
        self.assertEqual(self.verdict(response), mod.READY)

    def test_ready_mentions_a_later_failed_build(self):
        response = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"),
                             log("FAILED", "2026-10-25T10:00:00.000Z", message="Catalog unavailable"))
        verdict, detail = mod.index_readiness(response, ORG_CREATED)
        self.assertEqual(verdict, mod.READY)
        self.assertIn("Catalog unavailable", detail)

    def test_ready_mentions_a_later_build_that_failed_on_a_snapshot_not_yet_active(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [
                log("FAILED", "2026-10-25T10:00:00.000Z", message="Catalog unavailable")]}]},
        ]}
        verdict, detail = mod.index_readiness(response, ORG_CREATED)
        self.assertEqual(verdict, mod.READY)
        self.assertIn("Catalog unavailable", detail)

    def test_a_failure_on_a_snapshot_not_yet_active_with_no_active_snapshot_is_failed(self):
        response = snapshots(log("FAILED", "2026-10-25T10:00:00.000Z", message="Catalog unavailable"), status="PENDING")
        verdict, detail = mod.index_readiness(response, ORG_CREATED)
        self.assertEqual(verdict, mod.FAILED)
        self.assertIn("Catalog unavailable", detail)
        # Completed here but not yet active: activation follows. Failed on an expired snapshot: no index.
        self.assertEqual(self.verdict(snapshots(log("COMPLETED", "2026-10-25T10:00:00.000Z"), status="PENDING")),
                         mod.BUILDING)
        self.assertEqual(self.verdict(snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z"), status="PENDING")),
                         mod.NO_INDEX)
        self.assertEqual(self.verdict(snapshots(log("FAILED", "2026-10-25T10:00:00.000Z"), status="EXPIRED")),
                         mod.NO_INDEX)

    def test_a_build_completed_here_awaiting_activation_over_an_inherited_one_is_building(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-09-01T10:00:00.000Z")]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-25T10:00:00.000Z")]}]},
        ]}
        self.assertEqual(self.verdict(response), mod.BUILDING)

    def test_an_inherited_failure_on_a_snapshot_not_yet_active_is_not_this_orgs_verdict(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-09-01T10:00:00.000Z")]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("FAILED", "2026-09-02T10:00:00.000Z")]}]},
        ]}
        self.assertEqual(self.verdict(response), mod.NOT_BUILT_HERE)
        self.assertEqual(self.verdict({"snapshots": [response["snapshots"][1]]}), mod.NO_INDEX)

    def test_a_build_running_on_a_snapshot_not_yet_active_is_building(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-09-01T10:00:00.000Z")]}]},
            {"activationStatus": "PENDING", "snapshotIndexes": [{"indexLogs": [log("IN_PROGRESS", None)]}]},
        ]}
        self.assertEqual(self.verdict(response), mod.BUILDING)
        self.assertEqual(self.verdict({"snapshots": [response["snapshots"][1]]}), mod.BUILDING)

    def test_an_unrecognised_status_is_reported_not_called_failed(self):
        verdict, detail = mod.index_readiness(snapshots(log("QUEUED", None)), ORG_CREATED)
        self.assertEqual(verdict, mod.BUILDING)
        self.assertIn("QUEUED", detail)

    def test_an_unreadable_creation_date_is_an_error_not_a_pass(self):
        # Treating it as "any completed build counts" would call an inherited build Ready.
        response = snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z"))
        for created in (None, "", "not a date", 12345):
            with self.subTest(created=created):
                with self.assertRaises(ValueError):
                    mod.index_readiness(response, created)

    def test_a_stale_in_progress_log_on_an_expired_snapshot_does_not_block_the_verdict(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-09-01T10:00:00.000Z")]}]},
            {"activationStatus": "EXPIRED", "snapshotIndexes": [{"indexLogs": [log("IN_PROGRESS", None)]}]},
        ]}
        self.assertEqual(self.verdict(response), mod.NOT_BUILT_HERE)

    def test_a_dated_unrecognised_status_is_terminal_not_building(self):
        verdict, detail = mod.index_readiness(snapshots(log("CANCELLED", "2026-10-20T10:00:00.000Z")), ORG_CREATED)
        self.assertEqual(verdict, mod.FAILED)
        self.assertIn("CANCELLED", detail)

    def test_an_unparseable_time_is_undated_not_a_crash(self):
        self.assertIsNone(mod._parse_time("yesterday"))
        self.assertEqual(self.verdict(snapshots(log("IN_PROGRESS", "yesterday"))), mod.BUILDING)


class _Response:
    def __init__(self, status, body, text=None):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else str(body)

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class CheckSearchIndexReadinessTask(unittest.TestCase):
    """The task wrapper, with `requests` replaced: HTTP errors, bad bodies and strict."""

    def run_task(self, snapshots_response, org_response, strict=False):
        import sys
        import types

        fake = types.ModuleType("requests")
        fake.get = lambda url, **kw: snapshots_response if url.endswith("/snapshots") else org_response
        task = object.__new__(mod.CheckSearchIndexReadiness)
        task.options = {"strict": strict}
        task.project_config = types.SimpleNamespace(project__package__api_version="68.0")
        task.org_config = types.SimpleNamespace(instance_url="https://example.my.salesforce.com", access_token="t")
        task.logger = types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)
        saved = sys.modules.get("requests")
        sys.modules["requests"] = fake
        try:
            return mod.CheckSearchIndexReadiness._run_task(task)
        finally:
            if saved is None:
                del sys.modules["requests"]
            else:
                sys.modules["requests"] = saved

    ORG = _Response(200, {"records": [{"CreatedDate": ORG_CREATED}]})

    def test_ready_returns_the_verdict(self):
        result = self.run_task(_Response(200, snapshots(log("COMPLETED", "2026-10-27T22:18:30.000Z"))), self.ORG, strict=True)
        self.assertEqual(result["verdict"], mod.READY)

    def test_strict_fails_when_not_ready_and_reports_otherwise(self):
        inherited = _Response(200, snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z")))
        self.assertEqual(self.run_task(inherited, self.ORG)["verdict"], mod.NOT_BUILT_HERE)
        with self.assertRaisesRegex(mod.CumulusCIException, "not ready"):
            self.run_task(inherited, self.ORG, strict=True)

    def test_http_error_non_json_and_bad_shapes_raise_a_task_error(self):
        # The message is asserted, not only the type: offline, CumulusCIException is plain
        # Exception, so a bare AttributeError would satisfy assertRaises.
        for snaps, org, message in (
            (_Response(500, {}, "server error"), self.ORG, "Could not read the search index snapshots"),
            (_Response(200, ValueError("not json"), "<html>"), self.ORG, "was not JSON"),
            (_Response(200, ["not", "a", "dict"]), self.ORG, "Unexpected search index snapshots response"),
            (_Response(200, {"snapshots": []}), _Response(200, {"records": []}), "Could not read Organization.CreatedDate"),
            (_Response(200, {"snapshots": []}), _Response(200, {"records": [{"CreatedDate": None}]}), "CreatedDate is unreadable"),
            (_Response(200, {"snapshots": []}), _Response(200, {"records": [{"CreatedDate": "soon"}]}), "CreatedDate is unreadable"),
        ):
            with self.subTest(message=message):
                with self.assertRaisesRegex(mod.CumulusCIException, message):
                    self.run_task(snaps, org)


class OptionValues(unittest.TestCase):
    """todo 488: strict, raise_on_failure, build_type and activation_type go through the shared
    helpers: blank is the default, padded is read, a list or a non-boolean is refused by name
    before any request."""

    INHERITED = _Response(200, snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z")))

    def run_check(self, strict):
        import types

        calls = []

        def get(url, **kw):
            calls.append(url)
            return self.INHERITED if url.endswith("/snapshots") else CheckSearchIndexReadinessTask.ORG
        task = object.__new__(mod.CheckSearchIndexReadiness)
        task.options = {"strict": strict}
        task.project_config = types.SimpleNamespace(project__package__api_version="68.0")
        task.org_config = types.SimpleNamespace(instance_url="https://x", access_token="t")
        task.logger = types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)
        fake = types.ModuleType("requests")
        fake.get = get
        with unittest.mock.patch.dict(sys.modules, {"requests": fake}):
            try:
                return mod.CheckSearchIndexReadiness._run_task(task)["verdict"], calls
            except Exception as exc:
                return str(exc), calls

    def test_strict_blank_is_false_and_padded_is_read(self):
        for value in (None, "", "   ", " false ", 0, "off"):
            with self.subTest(value=value):
                verdict, calls = self.run_check(value)
                self.assertEqual(verdict, mod.NOT_BUILT_HERE)
                self.assertTrue(calls)  # the report needs the requests: none sent fails here
        for value in (" true ", "on", "Y", 1):
            with self.subTest(value=value):
                verdict, calls = self.run_check(value)
                self.assertIn("not ready", verdict)
                self.assertTrue(calls)

    def test_strict_refused_by_name_before_any_request(self):
        for value, needle in ((["true"], "strict must be a single value"), ("maybe", "strict must be true or false")):
            with self.subTest(value=value):
                verdict, calls = self.run_check(value)
                self.assertIn(needle, verdict)
                self.assertEqual(calls, [])

    def run_rebuild(self, **options):
        import types

        posts = []

        def post(url, json=None, **kw):
            posts.append(json)
            return _Response(500, {}, "boom")
        task = object.__new__(mod.RebuildSearchIndex)
        task.options = options
        task.project_config = types.SimpleNamespace(project__package__api_version="68.0")
        task.org_config = types.SimpleNamespace(instance_url="https://x", access_token="t")
        task.logger = types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)
        fake = types.ModuleType("requests")
        fake.post = post
        fake.RequestException = OSError
        with unittest.mock.patch.dict(sys.modules, {"requests": fake}):
            try:
                mod.RebuildSearchIndex._run_task(task)
                return None, posts
            except Exception as exc:
                return str(exc), posts

    def test_rebuild_blank_is_the_default_and_padded_is_read(self):
        # Every case expects the POST: a run that sends none fails the posts assertion.
        for options, body, raises in (
            # raise_on_failure defaults to True (todo 312: wait_for_org_readiness needs the build).
            ({}, ("FULL", "IMMEDIATE"), True),
            ({"build_type": "", "activation_type": "  ", "raise_on_failure": "  "}, ("FULL", "IMMEDIATE"), True),
            ({"build_type": None, "activation_type": None, "raise_on_failure": None}, ("FULL", "IMMEDIATE"), True),
            ({"raise_on_failure": "false"}, ("FULL", "IMMEDIATE"), False),
            ({"build_type": " INCREMENTAL ", "raise_on_failure": " true "}, ("INCREMENTAL", "IMMEDIATE"), True),
            ({"raise_on_failure": "on"}, ("FULL", "IMMEDIATE"), True),
            ({"raise_on_failure": 0}, ("FULL", "IMMEDIATE"), False),
        ):
            with self.subTest(options=options):
                err, posts = self.run_rebuild(**options)
                self.assertEqual([(p["buildType"], p["snapshot"]["activationType"]) for p in posts], [body])
                self.assertEqual(err is not None and "could not be started" in err, raises, err)

    def test_rebuild_refused_by_name_before_any_request(self):
        for options, needle in (
            ({"raise_on_failure": ["true"]}, "raise_on_failure must be a single value"),
            ({"raise_on_failure": "maybe"}, "raise_on_failure must be true or false"),
            ({"build_type": ["FULL"]}, "build_type must be a single value"),
            ({"activation_type": ["IMMEDIATE"]}, "activation_type must be a single value"),
        ):
            with self.subTest(options=options):
                err, posts = self.run_rebuild(**options)
                self.assertIn(needle, err or "")
                self.assertEqual(posts, [])

    def test_no_offline_process_bool_arg_left_to_drift(self):
        # Every boolean option goes through soql_utils.option_flag; the old offline fallback read
        # "maybe" as False and "on" as False, where CumulusCI refuses one and accepts the other.
        self.assertFalse(hasattr(mod, "process_bool_arg"))


class RebuildRecordsTheRequestTime(unittest.TestCase):
    """A started build saves the server time of the request in the org config (todo 545)."""

    def run_rebuild(self, headers, save_error=None):
        import types

        class Org(types.SimpleNamespace):
            def save(self):
                self.saves += 1
                if save_error:
                    raise save_error

        resp = _Response(201, {"snapshot": {"id": "1Av", "activationStatus": "ACTIVE"}})
        resp.headers = headers
        task = object.__new__(mod.RebuildSearchIndex)
        task.options = {}
        task.project_config = types.SimpleNamespace(project__package__api_version="68.0")
        task.org_config = Org(instance_url="https://x", access_token="t", config={}, saves=0)
        warnings = []
        task.logger = types.SimpleNamespace(info=lambda *a: None, warning=warnings.append)
        fake = types.ModuleType("requests")
        fake.post = lambda url, **kw: resp
        fake.RequestException = OSError
        with unittest.mock.patch.dict(sys.modules, {"requests": fake}):
            result = mod.RebuildSearchIndex._run_task(task)
        return result, task.org_config, warnings

    def test_the_date_header_is_saved_and_returned(self):
        result, org, warnings = self.run_rebuild({"Date": "Sun, 29 Nov 2026 11:45:59 GMT"})
        self.assertEqual(result["requested_at"], "2026-11-29T11:45:59.000Z")
        self.assertEqual(org.config[mod.REQUESTED_AT_KEY], "2026-11-29T11:45:59.000Z")
        self.assertEqual(org.saves, 1)
        self.assertEqual(warnings, [])
        # The wait reads it with the same parser as the build logs' timestamps.
        self.assertEqual(mod._parse_time(result["requested_at"]).isoformat(), "2026-11-29T11:45:59+00:00")

    def test_no_readable_date_saves_nothing_and_warns(self):
        for headers in ({}, {"Date": "yesterday"}):
            with self.subTest(headers=headers):
                result, org, warnings = self.run_rebuild(headers)
                self.assertIsNone(result["requested_at"])
                self.assertEqual((org.config, org.saves), ({}, 0))
                self.assertEqual(len(warnings), 1)

    def test_a_save_that_fails_warns_and_keeps_the_value_for_this_run(self):
        result, org, warnings = self.run_rebuild({"Date": "Sun, 29 Nov 2026 11:45:59 GMT"}, OSError("read-only"))
        self.assertEqual(org.config[mod.REQUESTED_AT_KEY], "2026-11-29T11:45:59.000Z")
        self.assertIn("read-only", warnings[0])


if __name__ == "__main__":
    unittest.main()
