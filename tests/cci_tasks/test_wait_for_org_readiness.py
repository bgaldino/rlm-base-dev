"""Offline fixtures for tasks/rlm_wait_for_org_readiness.py (todo 312).

The build is done only when the decision table refreshes and the search index build it
started have both finished. What matters:
- the tables waited on are exactly those the refresh steps of refresh_all_decision_tables name for the
  current flags: when: conditions are evaluated, nested flows followed, step options win
  over task options, and names dedupe case-insensitively as the refresh task does;
- a rebuild in flight is not done, even when an earlier build completed (the build starts
  one at step 27.5 on an org that may already have one);
- a build inherited from a template is not done, and a failed build fails at once rather
  than waiting out the timeout;
- a running refresh, a table not built in this org, a Stale table or a Failed one is not
  done; an expected table missing from the org or not Active is skipped and logged, as the
  refresh task skips it;
- tables and the index are rechecked every poll, so a refresh that starts late is still
  waited on, and so is a rebuild that shows up after an earlier build read done;
- a refresh counts as running unless its status is a finished one, so the sObject's
  "In Progress" (with a space) and any unknown status keep the wait going;
- with the time rebuild_search_index requested a build (saved in the org config), only builds
  finished after it count: on a rerun an earlier COMPLETED build does not pass the wait and an
  earlier FAILED one does not fail it; with no request time recorded nothing changes;
- a missing index build fails after a short grace; tables still pending with no refresh
  running fail once nothing has changed for their own grace (any change in what is
  pending, or a check that hit a connection error, restarts it);
- a connection error or HTTP 5xx is retried; any other HTTP error fails;
- no readable table, or a probe that does not compile, is a failure, not a pass.
Stdlib plus jinja2 (a CumulusCI dependency). Run with: python tests/cci_tasks/test_wait_for_org_readiness.py
"""
import importlib.util
import json
import re
import sys
import types
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))  # the module imports tasks.soql_utils and tasks.rlm_rebuild_search_index
_spec = importlib.util.spec_from_file_location("_wait_for_org_readiness", REPO / "tasks" / "rlm_wait_for_org_readiness.py")
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

ORG_CREATED = "2026-10-16T03:20:32.000+0000"


def snapshots(*logs, status="ACTIVE"):
    return {"snapshots": [{"activationStatus": status, "snapshotIndexes": [{"indexLogs": list(logs)}]}]}


def log(status, completed, message=None):
    return {"indexBuildStatus": status, "completionTime": completed, "indexBuildType": "FULL", "message": message}


def anon(success=False, compiled=True, message=None, problem=None):
    return {"compiled": compiled, "success": success, "exceptionMessage": message, "compileProblem": problem}


def table(name, staleness="Fresh", refresh="Completed", built=True, reason=None, active=True):
    return {"name": name, "active": active, "staleness": staleness, "refresh": refresh, "built": built,
            "reason": reason}


def probe(*tables):
    """What the probe's System.assert(false, ...) returns for these tables."""
    return anon(message="System.AssertException: Assertion Failed: TABLES:" + json.dumps(list(tables)))


def state_of(*tables, expected=None):
    """decision_table_state for these rows, expecting exactly them unless told otherwise."""
    return mod.decision_table_state(probe(*tables), expected if expected is not None else [t["name"] for t in tables])


class FakeProject:
    """The slice of a CumulusCI project config refreshed_tables reads."""

    def __init__(self, flows, tasks, **flags):
        self.flows, self.tasks = flows, tasks
        self.project__package__api_version = "68.0"
        for key, value in flags.items():
            setattr(self, key, value)

    def get_flow(self, name):
        return types.SimpleNamespace(config={"steps": self.flows[name]})

    def get_task(self, name):
        class_path, options = self.tasks[name]
        return types.SimpleNamespace(class_path=class_path, options=options)


def refresh_task(names):
    return (mod.REFRESH_TASK_CLASS, {"developerNames": names})


def project_refreshing(*names):
    """A project whose refresh flow refreshes these tables in one step."""
    return FakeProject({mod.REFRESH_FLOW: {1: {"task": "refresh_all"}}},
                       {"refresh_all": refresh_task(",".join(names))})


class RefreshedTables(unittest.TestCase):

    def test_follows_when_nested_flows_step_options_and_dedupes(self):
        flows = {
            mod.REFRESH_FLOW: {
                1: {"task": "sync_pricing"},
                2: {"task": "refresh_pricing"},
                3: {"task": "refresh_rating", "when": "project_config.project__custom__rating"},
                4: {"task": "refresh_dro", "when": "project_config.project__custom__dro"},
                5: {"flow": "more_refreshes"},
                10: {"task": "refresh_pricing", "options": {"developerNames": "Commerce Lookup, price book entries"}},
            },
            "more_refreshes": {1: {"task": "refresh_asset"}},
        }
        tasks = {
            "sync_pricing": ("tasks.other.SyncPricing", {"developerNames": "Not A Table"}),
            "refresh_pricing": refresh_task("Price Book Entries,Pricing Discovery"),
            "refresh_rating": refresh_task(["Rating Discovery"]),
            "refresh_dro": refresh_task("DRO Table"),
            "refresh_asset": refresh_task(" Asset Rate , "),
        }
        project = FakeProject(flows, tasks, project__custom__rating=True, project__custom__dro=False)
        # Steps sort numerically (10 after 5); the duplicate keeps its first spelling.
        self.assertEqual(mod.refreshed_tables(project, types.SimpleNamespace()),
                         ["Price Book Entries", "Pricing Discovery", "Rating Discovery", "Asset Rate",
                          "Commerce Lookup"])

    def test_when_applies_to_task_steps_only_and_version_keys_sort(self):
        flows = {mod.REFRESH_FLOW: {"1.10": {"task": "b"}, "1.2": {"task": "a"},
                                    3: {"flow": "inner", "when": "false"}},
                 "inner": {1: {"task": "c"}}}
        tasks = {"a": refresh_task("A"), "b": refresh_task("B"), "c": refresh_task("C")}
        # CumulusCI never evaluates `when` on a flow step, so the nested flow is still walked.
        self.assertEqual(mod.refreshed_tables(FakeProject(flows, tasks), types.SimpleNamespace()), ["A", "B", "C"])

    def test_org_config_is_available_to_when(self):
        project = FakeProject({mod.REFRESH_FLOW: {1: {"task": "t", "when": "org_config.scratch"}}},
                              {"t": refresh_task("A")})
        self.assertEqual(mod.refreshed_tables(project, types.SimpleNamespace(scratch=True)), ["A"])
        self.assertEqual(mod.refreshed_tables(project, types.SimpleNamespace(scratch=False)), [])

    def test_the_real_flow_reads_and_tracks_the_flags(self):
        # Against cumulusci.yml itself, so the walker and the flow cannot drift apart.
        try:
            from cumulusci.core.config import UniversalConfig, BaseProjectConfig
        except ImportError:
            self.skipTest("cumulusci not installed")
        project = BaseProjectConfig(UniversalConfig(), repo_info={"root": str(REPO)})
        org = types.SimpleNamespace(scratch=True)
        custom = project.config["project"]["custom"]
        names = mod.refreshed_tables(project, org)
        self.assertTrue(names)
        self.assertEqual(len({n.lower() for n in names}), len(names))
        with unittest.mock.patch.dict(custom, {"rating": False, "dro": False}):
            fewer = mod.refreshed_tables(project, org)
        with unittest.mock.patch.dict(custom, {"rating": True, "dro": True}):
            more = mod.refreshed_tables(project, org)
        self.assertLess(set(fewer), set(more))

    def test_the_workshop_flow_names_only_its_default_pricing_refresh(self):
        # The partner workshop guide runs the wait with -o refresh_flow prepare_partner_workshop,
        # so it waits on the tables that flow refreshes and not on every table, which a
        # template-spun org has not built.
        try:
            from cumulusci.core.config import UniversalConfig, BaseProjectConfig
        except ImportError:
            self.skipTest("cumulusci not installed")
        project = BaseProjectConfig(UniversalConfig(), repo_info={"root": str(REPO)})
        org = types.SimpleNamespace(scratch=False)
        expected = mod.requested_names(project.get_task("refresh_dt_default_pricing").options["developerNames"],
                                       "developerNames")
        self.assertTrue(expected)
        self.assertEqual(mod.refreshed_tables(project, org, "prepare_partner_workshop"), expected)
        self.assertLess(set(expected), set(mod.refreshed_tables(project, org)))

    def test_every_table_the_repo_maps_to_a_pricing_recipe_is_waited_on(self):
        # sync_pricing_data refreshes the recipe's mapped tables but names none, so the walker cannot
        # see them there: a mapped table missing from the refresh lists is never waited on, as
        # RLM_CostBookEntries was. Each payload is checked under only the flags that load it.
        try:
            from cumulusci.core.config import UniversalConfig, BaseProjectConfig
        except ImportError:
            self.skipTest("cumulusci not installed")
        payload_flags = {"core_ngp_default.json": set(), "prm_ngp_default.json": {"prm", "prm_pricing"}}
        payloads = {p.name: p for p in (REPO / "datasets/tooling/PricingRecipeTableMappings").glob("*.json")}
        self.assertEqual(set(payloads), set(payload_flags), "add a new payload here with the flags that load it")
        project = BaseProjectConfig(UniversalConfig(), repo_info={"root": str(REPO)})
        gates = ("rating", "commerce", "tso", "prm", "prm_pricing", "dro")
        for name, on in payload_flags.items():
            mapped = {row["decisionTableDeveloperName"] for row in json.loads(payloads[name].read_text())}
            self.assertTrue(mapped)
            with self.subTest(payload=name), \
                 unittest.mock.patch.dict(project.config["project"]["custom"], {g: g in on for g in gates}):
                waited_on = mod.refreshed_tables(project, types.SimpleNamespace(scratch=True))
                self.assertEqual(mapped - set(waited_on), set())


class DecisionTableState(unittest.TestCase):

    def test_fresh_and_finished_is_done(self):
        state, detail, notes = state_of(table("Price Book Entries"), table("Asset Rate", "Not comparable"))
        self.assertEqual(state, mod.DONE)
        self.assertIn("All 2 active tables", detail)
        self.assertEqual(notes, {"skipped": [], "warned": []})

    def test_a_running_refresh_waits_and_is_named(self):
        # The sObject spells it "In Progress"; an unknown status must not pass the wait.
        for status in ("Initiated", "In Progress", "InProgress", "Queued", "SomethingNew"):
            with self.subTest(status=status):
                state, detail, _ = state_of(table("Price Book Entries", "Stale", status, built=False))
                self.assertEqual(state, mod.WAITING)
                self.assertIn("refreshing: Price Book Entries", detail)

    def test_finished_or_blank_statuses_are_not_running(self):
        for status in ("Completed", "CompletedWithWarnings", "Completed With Warnings", None, ""):
            with self.subTest(status=status):
                self.assertFalse(mod.refresh_running(status))
                self.assertEqual(state_of(table("Price Book Entries", refresh=status))[0], mod.DONE)

    def test_a_stale_table_built_here_waits(self):
        state, detail, _ = state_of(table("Asset Rate", "Stale"))
        self.assertEqual(state, mod.WAITING)
        self.assertTrue(detail.startswith(mod.IDLE_PREFIX))
        self.assertIn("stale: Asset Rate", detail)

    def test_a_table_not_built_here_waits_even_if_fresh(self):
        # A template's sync is not this org's: Fresh but never built here is still pending.
        for staleness in ("Stale", "Fresh"):
            with self.subTest(staleness=staleness):
                state, detail, notes = state_of(table("Price Book Entries"),
                                                table("Rating Discovery", staleness, None, built=False))
                self.assertEqual(state, mod.WAITING)
                self.assertTrue(detail.startswith(mod.IDLE_PREFIX))
                self.assertIn("not built in this org yet: Rating Discovery", detail)
                self.assertEqual(notes["skipped"], [])

    def test_a_stale_table_with_another_refresh_running_waits_on_both(self):
        state, detail, _ = state_of(table("Asset Rate", "Stale"), table("Price Book Entries", "Stale", "In Progress"))
        self.assertEqual(state, mod.WAITING)
        self.assertIn("refreshing: Price Book Entries", detail)
        self.assertIn("stale: Asset Rate", detail)
        self.assertFalse(detail.startswith(mod.IDLE_PREFIX))

    def test_expected_tables_missing_or_inactive_are_skipped_not_waited_on(self):
        # The refresh task skips them too, so they would never finish.
        state, _, notes = state_of(table("Price Book Entries"), table("Old Table", "Stale", built=False, active=False),
                                   expected=["Price Book Entries", "Old Table", "Commerce Lookup"])
        self.assertEqual(state, mod.DONE)
        self.assertEqual(notes["skipped"], ["Commerce Lookup (not in this org)", "Old Table (not Active)"])

    def test_every_expected_table_inactive_is_a_failure_not_a_pass(self):
        state, detail, _ = state_of(table("Old Table", "Stale", built=False, active=False))
        self.assertEqual(state, mod.FAILED)
        self.assertIn("is Active", detail)

    def test_names_match_case_insensitively(self):
        state, _, notes = state_of(table("Price Book Entries"), expected=["price book entries"])
        self.assertEqual(state, mod.DONE)
        self.assertEqual(notes["skipped"], [])

    def test_a_failed_refresh_waits_idle_naming_table_and_reason(self):
        state, detail, _ = state_of(table("Asset Rate", "Stale", "Failed", reason="Source query timed out"))
        self.assertEqual(state, mod.WAITING)
        self.assertTrue(detail.startswith(mod.IDLE_PREFIX))
        self.assertIn("Asset Rate (Source query timed out)", detail)

    def test_a_failed_refresh_with_another_running_keeps_waiting(self):
        state, detail, _ = state_of(table("Asset Rate", "Stale", "Failed"), table("Price Book Entries", "Stale", "In Progress"))
        self.assertEqual(state, mod.WAITING)
        self.assertFalse(detail.startswith(mod.IDLE_PREFIX))
        self.assertIn("failed: Asset Rate", detail)

    def test_warnings_are_noted_with_their_reason(self):
        state, _, notes = state_of(table("Asset Rate", refresh="CompletedWithWarnings", reason="3 rows skipped"))
        self.assertEqual(state, mod.DONE)
        self.assertEqual(notes["warned"], ["Asset Rate (3 rows skipped)"])

    def test_no_readable_table_is_a_failure_not_a_pass(self):
        state, detail, _ = mod.decision_table_state(probe(), ["Price Book Entries"])
        self.assertEqual(state, mod.FAILED)
        self.assertIn("None of the 1", detail)

    def test_a_probe_that_does_not_compile_fails_naming_the_controller(self):
        state, detail, _ = mod.decision_table_state(
            anon(compiled=False, problem="Invalid type: RLM_DecisionTableManagerController"), ["A"])
        self.assertEqual(state, mod.FAILED)
        self.assertIn("deploy_post_build_support", detail)

    def test_any_other_exception_or_unreadable_output_fails(self):
        state, detail, _ = mod.decision_table_state(anon(message="System.LimitException: Too many SOQL queries"), ["A"])
        self.assertEqual(state, mod.FAILED)
        self.assertIn("Too many SOQL", detail)
        self.assertEqual(mod.decision_table_state(anon(message="Assertion Failed: TABLES:[{oops"), ["A"])[0], mod.FAILED)
        self.assertEqual(mod.decision_table_state(anon(success=True), ["A"])[0], mod.FAILED)

    def test_the_probe_asks_for_the_named_tables_and_emits_the_fields_the_parser_reads(self):
        body = mod.decision_table_probe(["Price Book Entries", "O'Brien \\ Rates"])
        for marker in (mod.TABLES_PREFIX, "RLM_DecisionTableManagerController.getDecisionTables()",
                       "'price book entries'", "'o\\'brien \\\\ rates'", "t.apiName.toLowerCase()",
                       "'name'", "'active'", "'staleness'", "'refresh'", "'reason'", "'built'",
                       "t.lastSyncDate > created"):
            self.assertIn(marker, body)


class SearchIndexState(unittest.TestCase):

    def state(self, response, created=ORG_CREATED):
        return mod.search_index_state(response, created)[0]

    def test_a_completed_build_after_creation_with_none_in_flight_is_done(self):
        self.assertEqual(self.state(snapshots(log("COMPLETED", "2026-10-27T22:18:30.000Z"))), mod.DONE)

    def test_a_rebuild_in_flight_waits_even_with_an_earlier_completed_build(self):
        # index_readiness calls this Ready; the build is not done until the rebuild finishes.
        response = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"), log("IN_PROGRESS", None))
        self.assertEqual(self.state(response), mod.WAITING)

    def test_a_build_in_flight_on_a_snapshot_not_yet_active_waits(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]},
            {"activationStatus": "PENDING", "snapshotIndexes": [{"indexLogs": [log("IN_PROGRESS", None)]}]},
        ]}
        self.assertEqual(self.state(response), mod.WAITING)

    def test_an_in_progress_log_on_an_expired_snapshot_does_not_hold_the_wait(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]},
            {"activationStatus": "EXPIRED", "snapshotIndexes": [{"indexLogs": [log("IN_PROGRESS", None)]}]},
        ]}
        self.assertEqual(self.state(response), mod.DONE)

    def test_an_inherited_build_only_waits(self):
        self.assertEqual(self.state(snapshots(log("COMPLETED", "2026-09-01T10:00:00.000Z"))), mod.WAITING)
        self.assertEqual(self.state({"snapshots": []}), mod.WAITING)
        self.assertEqual(self.state(None), mod.WAITING)

    def test_a_failed_newest_build_fails_even_if_an_earlier_one_completed(self):
        response = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"),
                             log("FAILED", "2026-10-25T10:00:00.000Z", message="Catalog unavailable"))
        state, detail = mod.search_index_state(response, ORG_CREATED)
        self.assertEqual(state, mod.FAILED)
        self.assertIn("Catalog unavailable", detail)

    def test_a_rebuild_that_failed_on_a_snapshot_not_yet_active_fails_even_with_an_earlier_active_build(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [
                log("FAILED", "2026-10-25T10:00:00.000Z", message="Catalog unavailable")]}]},
        ]}
        state, detail = mod.search_index_state(response, ORG_CREATED)
        self.assertEqual(state, mod.FAILED)
        self.assertIn("Catalog unavailable", detail)

    def test_a_failure_older_than_the_active_build_or_on_an_expired_snapshot_is_ignored(self):
        older = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-25T10:00:00.000Z")]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("FAILED", "2026-10-20T10:00:00.000Z")]}]},
        ]}
        self.assertEqual(self.state(older), mod.DONE)
        expired = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]},
            {"activationStatus": "EXPIRED", "snapshotIndexes": [{"indexLogs": [log("FAILED", "2026-10-25T10:00:00.000Z")]}]},
        ]}
        self.assertEqual(self.state(expired), mod.DONE)

    def test_a_failed_build_on_a_snapshot_not_yet_active_with_no_active_build_fails_at_once(self):
        response = snapshots(log("FAILED", "2026-10-25T10:00:00.000Z", message="Catalog unavailable"), status="NONE")
        self.assertEqual(self.state(response), mod.FAILED)

    def test_a_pending_snapshot_failure_fails_and_one_still_running_waits(self):
        active = {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]}
        failed = {"activationStatus": "PENDING", "snapshotIndexes": [{"indexLogs": [log("FAILED", "2026-10-25T10:00:00.000Z")]}]}
        self.assertEqual(self.state({"snapshots": [active, failed]}), mod.FAILED)
        running = {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("IN_PROGRESS", None)]}]}
        self.assertEqual(self.state({"snapshots": [active, failed, running]}), mod.WAITING)

    def test_a_later_success_anywhere_supersedes_a_failure_on_a_snapshot_not_yet_active(self):
        failed = {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("FAILED", "2026-10-22T10:00:00.000Z")]}]}
        later_active = {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-25T10:00:00.000Z")]}]}
        self.assertEqual(self.state({"snapshots": [failed, later_active]}), mod.DONE)
        older_active = {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]}
        later_pending = {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-25T10:00:00.000Z")]}]}
        # Not done until it is active: the active index lacks what the newer build added.
        self.assertEqual(self.state({"snapshots": [older_active, failed, later_pending]}), mod.WAITING)
        failed_active = {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("FAILED", "2026-10-20T10:00:00.000Z")]}]}
        self.assertEqual(self.state({"snapshots": [failed_active, later_pending]}), mod.WAITING)
        later_pending["activationStatus"] = "ACTIVE"
        failed_active["activationStatus"] = "EXPIRED"
        self.assertEqual(self.state({"snapshots": [failed_active, later_pending]}), mod.DONE)

    def test_a_failure_on_a_snapshot_not_yet_active_from_before_the_org_is_ignored(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("FAILED", "2026-10-16T03:20:32.000Z")]}]},
        ]}
        self.assertEqual(self.state(response), mod.DONE)

    def test_a_build_completed_on_a_snapshot_not_yet_active_waits_without_the_no_build_grace(self):
        response = snapshots(log("COMPLETED", "2026-10-25T10:00:00.000Z"), status="NONE")
        state, detail = mod.search_index_state(response, ORG_CREATED)
        self.assertEqual(state, mod.WAITING)
        self.assertFalse(detail.startswith("No index build"), detail)
        # A spun org: the active snapshot holds only the template's build.
        response["snapshots"].append({"activationStatus": "ACTIVE", "snapshotIndexes": [
            {"indexLogs": [log("COMPLETED", "2026-09-01T10:00:00.000Z")]}]})
        state, detail = mod.search_index_state(response, ORG_CREATED)
        self.assertEqual(state, mod.WAITING)
        self.assertFalse(detail.startswith("No index build"), detail)

    def test_a_newer_build_in_another_terminal_status_on_a_snapshot_not_yet_active_fails(self):
        response = {"snapshots": [
            {"activationStatus": "ACTIVE", "snapshotIndexes": [{"indexLogs": [log("COMPLETED", "2026-10-20T10:00:00.000Z")]}]},
            {"activationStatus": "NONE", "snapshotIndexes": [{"indexLogs": [log("CANCELLED", "2026-10-25T10:00:00.000Z")]}]},
        ]}
        state, detail = mod.search_index_state(response, ORG_CREATED)
        self.assertEqual(state, mod.FAILED)
        self.assertIn("CANCELLED", detail)

    def test_an_unreadable_creation_date_is_an_error(self):
        with self.assertRaises(ValueError):
            mod.search_index_state(snapshots(log("COMPLETED", "2026-10-27T22:18:30.000Z")), "not a date")


class SearchIndexStateSinceTheRequest(unittest.TestCase):
    """A rerun against a built org (todo 545): only builds finished after the request count."""

    REQUESTED = "2026-10-28T10:00:00.000Z"

    def state(self, *logs, requested_at=REQUESTED):
        return mod.search_index_state(snapshots(*logs), ORG_CREATED, requested_at)

    def test_an_earlier_completed_build_does_not_pass_the_wait(self):
        state, detail = self.state(log("COMPLETED", "2026-10-27T22:18:30.000Z"))
        self.assertEqual(state, mod.WAITING)
        self.assertTrue(detail.startswith("No index build"), detail)
        self.assertIn(self.REQUESTED, detail)

    def test_an_earlier_failed_build_does_not_fail_the_wait(self):
        state, _ = self.state(log("COMPLETED", "2026-10-20T10:00:00.000Z"),
                              log("FAILED", "2026-10-27T22:18:30.000Z", message="Catalog unavailable"))
        self.assertEqual(state, mod.WAITING)

    def test_a_build_finished_after_the_request_decides(self):
        earlier = log("COMPLETED", "2026-10-27T22:18:30.000Z")
        self.assertEqual(self.state(earlier, log("COMPLETED", "2026-10-28T10:03:00.000Z"))[0], mod.DONE)
        state, detail = self.state(earlier, log("FAILED", "2026-10-28T10:03:00.000Z", message="Catalog unavailable"))
        self.assertEqual(state, mod.FAILED)
        self.assertIn("Catalog unavailable", detail)
        self.assertEqual(self.state(earlier, log("IN_PROGRESS", None))[0], mod.WAITING)

    def test_no_request_time_keeps_the_org_creation_cutoff(self):
        earlier = log("COMPLETED", "2026-10-27T22:18:30.000Z")
        for requested_at in (None, "", "not a date"):
            with self.subTest(requested_at=requested_at):
                self.assertEqual(self.state(earlier, requested_at=requested_at)[0], mod.DONE)

    def test_a_request_time_before_the_org_was_created_is_ignored(self):
        # The org config can outlive a scratch org recreated under the same alias.
        inherited = log("COMPLETED", "2026-09-01T10:00:00.000Z")
        state, detail = self.state(inherited, requested_at="2026-08-01T10:00:00.000Z")
        self.assertEqual(state, mod.WAITING)
        self.assertIn("the org was created", detail)
        self.assertEqual(self.state(log("COMPLETED", "2026-10-27T22:18:30.000Z"),
                                    requested_at="2026-08-01T10:00:00.000Z")[0], mod.DONE)


class OptionSeconds(unittest.TestCase):

    def test_blank_is_the_default_and_numbers_parse(self):
        self.assertEqual(mod._option_seconds(None, "t", 30), 30)
        self.assertEqual(mod._option_seconds("  ", "t", 30), 30)
        self.assertEqual(mod._option_seconds("600", "t", 30), 600)
        self.assertEqual(mod._option_seconds(45, "t", 30), 45)

    def test_nonsense_zero_and_negative_are_refused(self):
        for value in ("soon", "0", "-5", "1.5"):
            with self.subTest(value=value):
                with self.assertRaises(mod.TaskOptionsError):
                    mod._option_seconds(value, "t", 30)


class _Response:
    def __init__(self, body, status=200):
        self.status_code = status
        self._body = body
        self.text = str(body)

    def json(self):
        return self._body


class _RequestException(Exception):
    pass


def _reply(item):
    """A canned item: a body, a ready _Response, or an exception to raise."""
    if isinstance(item, Exception):
        raise item
    return item if isinstance(item, _Response) else _Response(item)


DONE_TABLES = probe(table("Price Book Entries"), table("Asset Rate"))
BUILT = snapshots(log("COMPLETED", "2026-10-27T22:18:30.000Z"))


class Polling(unittest.TestCase):
    """_run_task against canned responses, with sleep and the clock stubbed."""

    def run_task(self, dt_results, index_results, project=None, org_config=None, **options):
        """The canned lists are written for a check every 30 seconds; poll_seconds=None is the task's default."""
        task = object.__new__(mod.WaitForOrgReadiness)
        task.options = {"poll_seconds": "30", **options}
        task.org_config = org_config or types.SimpleNamespace(instance_url="https://x.example", access_token="t")
        task.project_config = project or project_refreshing("Price Book Entries", "Asset Rate")
        task.logger = unittest.mock.Mock()
        self.logger = task.logger
        dt, index = iter(dt_results), iter(index_results)
        calls = []
        last_index = []

        def next_index():
            # The index is read every poll; once the canned list runs out it keeps its last state.
            item = next(index, None) if index_results else None
            if item is None:
                return last_index[-1]
            last_index.append(item)
            return item

        def fake_get(url, headers=None, params=None, timeout=None):
            calls.append(url)
            if url.endswith("/query"):
                if isinstance(index_results[0], _Response) and len(index_results) == 1:
                    return index_results[0]    # an org that answers nothing
                return _Response({"records": [{"CreatedDate": ORG_CREATED}]})
            if url.endswith("/tooling/executeAnonymous"):
                return _reply(next(dt))
            return _reply(next_index())

        now = [0]    # a check takes no time; only the sleeps between checks move the clock
        self.slept = []

        def sleep(seconds):
            self.slept.append(seconds)
            now[0] += seconds

        requests = types.SimpleNamespace(get=fake_get, RequestException=_RequestException)
        with unittest.mock.patch.dict(sys.modules, {"requests": requests}), \
             unittest.mock.patch.object(mod.time, "sleep", side_effect=sleep), \
             unittest.mock.patch.object(mod.time, "monotonic", side_effect=lambda: now[0]):
            result = task._run_task()
        return result, calls

    def test_refresh_flow_names_the_flow_whose_tables_are_waited_on(self):
        flows = {mod.REFRESH_FLOW: {1: {"task": "main"}},
                 "repairs": {1: {"flow": mod.REFRESH_FLOW}, 2: {"task": "extra"}}}
        tasks = {"main": (mod.REFRESH_TASK_CLASS, {"developerNames": ["Asset Rate"]}),
                 "extra": (mod.REFRESH_TASK_CLASS, {"developerNames": ["Extra Table"]})}
        built = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"))
        for options, waited in (({"refresh_flow": "repairs"}, True), ({"refresh_flow": ""}, False), ({}, False)):
            rows = probe(table("Asset Rate"), table("Extra Table", built=False)) if waited else probe(table("Asset Rate"))
            _, calls = self.run_task([rows, probe(table("Asset Rate"), table("Extra Table"))], [built],
                                     project=FakeProject(flows, tasks), **options)
            probes = [c for c in calls if c.endswith("/executeAnonymous")]
            self.assertEqual(len(probes), 2 if waited else 1, options)
            first = self.logger.info.call_args_list[0].args[0]
            self.assertEqual("Extra Table" in first, waited, options)
            self.assertIn("repairs names" if waited else mod.REFRESH_FLOW, first)

    def test_waits_until_both_finish_in_the_same_check(self):
        building = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"), log("IN_PROGRESS", None))
        result, calls = self.run_task(
            [probe(table("Price Book Entries"), table("Asset Rate", "Stale", "InProgress")), DONE_TABLES, DONE_TABLES],
            [building, building, BUILT])
        self.assertIn("elapsed_seconds", result)
        self.assertEqual(sum(u.endswith("executeAnonymous") for u in calls), 3)
        self.assertEqual(sum(u.endswith("snapshots") for u in calls), 3)

    def test_a_rebuild_that_shows_up_after_an_earlier_build_read_done_is_waited_on(self):
        # Rerun: the first poll sees only the earlier build; step 27.5's rebuild shows up later.
        earlier = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"))
        rebuilding = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"), log("IN_PROGRESS", None))
        rebuilt = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"), log("COMPLETED", "2026-10-28T10:00:00.000Z"))
        refreshing = probe(table("Price Book Entries"), table("Asset Rate", "Stale", "In Progress"))
        result, calls = self.run_task([refreshing, refreshing, DONE_TABLES, DONE_TABLES],
                                      [earlier, rebuilding, rebuilding, rebuilt])
        self.assertIn("elapsed_seconds", result)
        self.assertEqual(sum(u.endswith("snapshots") for u in calls), 4)

    def test_with_the_request_time_saved_an_earlier_build_waits_for_the_new_one(self):
        # The rerun race (todo 545): the first polls see only the earlier build, the rebuild shows late.
        earlier = log("COMPLETED", "2026-10-20T10:00:00.000Z")
        org = types.SimpleNamespace(instance_url="https://x.example", access_token="t",
                                    config={mod.REQUESTED_AT_KEY: "2026-10-28T10:00:00.000Z"})
        result, calls = self.run_task(
            [DONE_TABLES] * 4,
            [snapshots(earlier), snapshots(earlier), snapshots(earlier, log("IN_PROGRESS", None)),
             snapshots(earlier, log("COMPLETED", "2026-10-28T10:03:00.000Z"))], org_config=org)
        self.assertIn("elapsed_seconds", result)
        self.assertEqual(sum(u.endswith("snapshots") for u in calls), 4)
        self.assertTrue(any("2026-10-28T10:00:00.000Z" in str(c) for c in self.logger.info.call_args_list))
        # Without it, the earlier build passes at the first poll, as before.
        result, calls = self.run_task([DONE_TABLES] * 4, [snapshots(earlier)])
        self.assertEqual(sum(u.endswith("snapshots") for u in calls), 1)

    def test_with_the_request_time_saved_an_earlier_failure_does_not_fail_the_wait(self):
        failed = log("FAILED", "2026-10-20T10:00:00.000Z", message="Catalog unavailable")
        org = types.SimpleNamespace(instance_url="https://x.example", access_token="t",
                                    config={mod.REQUESTED_AT_KEY: "2026-10-28T10:00:00.000Z"})
        result, _ = self.run_task([DONE_TABLES] * 3,
                                  [snapshots(failed), snapshots(failed, log("COMPLETED", "2026-10-28T10:03:00.000Z"))],
                                  org_config=org)
        self.assertIn("elapsed_seconds", result)

    def test_a_rebuild_that_fails_after_an_earlier_build_read_done_fails(self):
        earlier = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"))
        failed = snapshots(log("COMPLETED", "2026-10-20T10:00:00.000Z"),
                           log("FAILED", "2026-10-28T10:00:00.000Z", message="Catalog unavailable"))
        refreshing = probe(table("Price Book Entries"), table("Asset Rate", "Stale", "In Progress"))
        with self.assertRaisesRegex(Exception, "Catalog unavailable"):
            self.run_task([refreshing, DONE_TABLES], [earlier, failed])

    def test_a_refresh_that_starts_after_tables_looked_done_is_waited_on(self):
        building = snapshots(log("IN_PROGRESS", None))
        late = probe(table("Price Book Entries"), table("Asset Rate", "Stale", "In Progress"))
        result, calls = self.run_task([DONE_TABLES, late, DONE_TABLES], [building, BUILT])
        self.assertIn("elapsed_seconds", result)
        self.assertEqual(sum(u.endswith("executeAnonymous") for u in calls), 3)

    def test_a_queued_refresh_on_a_never_built_table_is_waited_on(self):
        # Fresh org: blank status until the queued refresh starts, then "In Progress", then built.
        queued = probe(table("Price Book Entries", "Stale", None, built=False), table("Asset Rate"))
        running = probe(table("Price Book Entries", "Stale", "In Progress", built=False), table("Asset Rate"))
        result, calls = self.run_task([queued, queued, running, running, DONE_TABLES], [BUILT])
        self.assertIn("elapsed_seconds", result)
        self.assertEqual(sum(u.endswith("executeAnonymous") for u in calls), 5)

    def test_only_the_refreshed_tables_are_asked_for_and_logged(self):
        self.run_task([DONE_TABLES], [BUILT])
        started = self.logger.info.call_args_list[0].args[0]
        self.assertIn("Waiting on the 2 decision tables", started)
        self.assertIn("Price Book Entries, Asset Rate", started)

    def test_a_flow_that_refreshes_nothing_fails_before_polling(self):
        empty = FakeProject({mod.REFRESH_FLOW: {1: {"task": "other"}}}, {"other": ("tasks.x.Other", {})})
        with self.assertRaisesRegex(Exception, "names no decision table"):
            self.run_task([], [], project=empty)

    def test_skipped_tables_are_logged_once(self):
        project = project_refreshing("Price Book Entries", "Asset Rate", "Commerce Lookup")
        building = snapshots(log("IN_PROGRESS", None))
        self.run_task([DONE_TABLES] * 3, [building, building, BUILT], project=project)
        logged = [c.args[0] for c in self.logger.info.call_args_list
                  if "Commerce Lookup (not in this org)" in c.args[0]]
        self.assertEqual(len(logged), 1)
        self.assertIn("not waited on", logged[0])

    def test_warnings_are_logged_once(self):
        warned = probe(table("Price Book Entries"),
                       table("Asset Rate", refresh="CompletedWithWarnings", reason="3 rows skipped"))
        building = snapshots(log("IN_PROGRESS", None))
        self.run_task([warned] * 3, [building, building, BUILT])
        logged = [c.args[0] for c in self.logger.info.call_args_list if "3 rows skipped" in c.args[0]]
        self.assertEqual(len(logged), 1)

    def test_a_failed_refresh_with_nothing_running_fails_after_the_grace(self):
        failed = probe(table("Price Book Entries"), table("Asset Rate", "Stale", "Failed", reason="Source query timed out"))
        with self.assertRaises(Exception) as caught:
            self.run_task([failed] * 100, [BUILT])
        self.assertIn("Source query timed out", str(caught.exception))
        self.assertIn("manage_decision_tables -o operation refresh", str(caught.exception))
        self.assertNotIn("Still pending", str(caught.exception))

    def test_a_connection_error_restarts_the_idle_grace(self):
        # Idle for 240s, then 4 failed checks (120s), then the refresh shows as running.
        stale = probe(table("Price Book Entries"), table("Asset Rate", "Stale"))
        running = probe(table("Price Book Entries"), table("Asset Rate", "Stale", "In Progress"))
        result, _ = self.run_task([stale] * 9 + [_RequestException("reset")] * 4 + [running, DONE_TABLES], [BUILT])
        self.assertIn("elapsed_seconds", result)

    def test_a_probe_that_throws_is_retried_for_a_minute_then_fails(self):
        limit = anon(message="System.LimitException: Too many SOQL queries: 101")
        result, _ = self.run_task([limit] * 6 + [DONE_TABLES], [BUILT], poll_seconds=None)
        self.assertEqual(result, {"elapsed_seconds": 60})
        with self.assertRaisesRegex(Exception, "Too many SOQL"):
            self.run_task([limit] * 20, [BUILT], poll_seconds=None)
        self.assertEqual(sum(self.slept), 60)

    def test_by_default_it_checks_every_10_seconds_for_up_to_20_minutes(self):
        building = snapshots(log("IN_PROGRESS", None))
        with self.assertRaisesRegex(Exception, "Still pending after 1200s"):
            self.run_task([DONE_TABLES] * 200, [building], poll_seconds=None)
        self.assertEqual(self.slept, [10] * 120)
        for option, default in (("poll_seconds", "10"), ("timeout_seconds", "1200")):
            self.assertIn(f"Default: {default}.", mod.WaitForOrgReadiness.task_options[option]["description"])

    def wait_for_index(self, *index_results, org_config=None):
        """wait_for_search_index with its own options. The empty reply list fails any probe of the tables."""
        import yaml
        entry = yaml.safe_load((REPO / "cumulusci.yml").read_text())["tasks"]["wait_for_search_index"]
        self.assertEqual(entry["class_path"], "tasks.rlm_wait_for_org_readiness.WaitForOrgReadiness")
        return self.run_task([], list(index_results), org_config=org_config, poll_seconds=None, **entry["options"])

    def test_the_index_only_wait_returns_at_once_on_an_active_completed_index(self):
        result, calls = self.wait_for_index(BUILT)
        self.assertEqual((result, self.slept), ({"elapsed_seconds": 0}, []))
        self.assertEqual([url.rsplit("/", 1)[1] for url in calls], ["query", "snapshots"])
        said = self.logger.info.call_args_list[-1].args[0]
        self.assertEqual(said, "[0s] Search index: FULL index build completed 2026-10-27T22:18:30.000Z.")
        self.assertNotIn("ecision table", str(self.logger.info.call_args_list))

    def test_the_index_only_wait_polls_until_the_snapshot_is_active(self):
        first = [snapshots(log("IN_PROGRESS", None), status="NONE"),
                 snapshots(log("COMPLETED", "2026-10-27T22:18:30.000Z"), status="NONE"), BUILT]
        result, _ = self.wait_for_index(*first)
        self.assertEqual((result, self.slept), ({"elapsed_seconds": 20}, [10, 10]))

    def test_the_index_only_wait_does_not_take_an_index_from_before_the_last_request(self):
        earlier = log("COMPLETED", "2026-10-20T10:00:00.000Z")
        org = types.SimpleNamespace(instance_url="https://x.example", access_token="t",
                                    config={mod.REQUESTED_AT_KEY: "2026-10-28T10:00:00.000Z"})
        result, _ = self.wait_for_index(
            snapshots(earlier), snapshots(earlier, log("COMPLETED", "2026-10-28T10:03:00.000Z")), org_config=org)
        self.assertEqual(result, {"elapsed_seconds": 10})

    def test_the_index_only_wait_retries_a_server_error(self):
        result, _ = self.wait_for_index(_Response("busy", 503), BUILT)
        self.assertEqual(result, {"elapsed_seconds": 10})

    def test_the_index_only_wait_stops_at_its_limit_with_what_it_read_and_the_cure(self):
        for status, logged, read in (
                ("NONE", log("IN_PROGRESS", None), "An index build is in progress (IN_PROGRESS)."),
                ("NONE", log("COMPLETED", "2026-10-27T22:18:30.000Z"), "waiting for its snapshot to become active.")):
            with self.subTest(read), self.assertRaises(Exception) as caught:
                self.wait_for_index(snapshots(logged, status=status))
            said = str(caught.exception)
            for part in ("after 900s", read, "resume", "HTTP 412"):
                self.assertIn(part, said)
            # A rebuild cancels a build in progress, so the cure is to wait again first.
            self.assertLess(said.index("Run wait_for_search_index again"), said.index("run rebuild_search_index"))
            self.assertNotIn("ecision table", said)
        with self.assertRaises(Exception) as caught:    # nothing could be read at all
            self.wait_for_index(_Response("busy", 503))
        self.assertIn("HTTP 503", str(caught.exception))
        self.assertNotIn("ecision table", str(caught.exception))

    def test_the_index_only_wait_fails_at_once_on_a_failed_index_and_after_the_grace_on_none(self):
        failed = snapshots(log("FAILED", "2026-10-27T22:18:30.000Z", "out of space"), status="NONE")
        with self.assertRaisesRegex(Exception, "Search index: .*FAILED.*out of space.*Run rebuild_search_index"):
            self.wait_for_index(failed)
        self.assertEqual(self.slept, [])
        with self.assertRaisesRegex(Exception, "No index build .*Run rebuild_search_index"):
            self.wait_for_index({"snapshots": []})
        self.assertEqual(sum(self.slept), mod.NO_INDEX_BUILD_GRACE_SECONDS)

    def test_search_index_only_blank_is_off_and_nonsense_is_refused(self):
        for value in ("", " ", None, "false"):
            _, calls = self.run_task([DONE_TABLES], [BUILT], search_index_only=value)
            self.assertTrue(any(url.endswith("/executeAnonymous") for url in calls), value)
        with self.assertRaisesRegex(Exception, "search_index_only"):
            self.run_task([DONE_TABLES], [BUILT], search_index_only="maybe")

    def test_neither_full_readiness_wait_sets_its_own_interval_or_limit(self):
        import yaml
        cci = yaml.safe_load((REPO / "cumulusci.yml").read_text())
        names = ("wait_for_org_readiness", "wait_for_snapshot_org_readiness")
        options = [cci["tasks"][n].get("options") or {} for n in names]
        options += [s.get("options") or {} for f in cci["flows"].values() for s in (f.get("steps") or {}).values()
                    if s.get("task") in names]
        self.assertEqual(len(options), 4)    # two tasks, each run by one step
        self.assertFalse({"poll_seconds", "timeout_seconds"} & {k for o in options for k in o})

    def test_the_final_index_build_starts_once_after_every_step_that_changes_what_it_indexes(self):
        import json
        import yaml
        cci = yaml.safe_load((REPO / "cumulusci.yml").read_text())

        def walk(flow):
            for number, step in sorted(cci["flows"][flow]["steps"].items(), key=lambda kv: float(kv[0])):
                if step.get("flow"):
                    yield from walk(step["flow"])
                else:
                    yield step["task"], step.get("when")

        steps = list(walk("prepare_rlm_org"))
        names = [task for task, _ in steps]
        # Once and with no condition: the wait at the end expects a build whatever the flags.
        self.assertEqual([when for task, when in steps if task == "rebuild_search_index"], [None])
        self.assertEqual(names[-1], "wait_for_org_readiness")
        # prepare_pricing_discovery ends with it, so the build harness times it inside step 27.
        self.assertEqual(list(walk("prepare_pricing_discovery"))[-1][0], "rebuild_search_index")
        started = names.index("rebuild_search_index")
        for task in ("insert_quantumbit_pcm_data", "insert_quantumbit_pricing_data",
                     "insert_mfg_pcm_data", "insert_mfg_pricing_data",
                     "insert_qb_guidedselling_products_data", "insert_mfg_guidedselling_products_data",
                     "configure_search_index",
                     "configure_product_discovery_settings"):
            self.assertNotIn(task, names[started:])
            self.assertIn(task, names[:started])
        # Every later step but the permission set assignments and table refreshes, by name. A step
        # added there has to be judged: if it changes products or the index configuration, it
        # belongs before the index build; if not, add it here.
        later = [t for t in names[started + 1:]
                 if t != "assign_permission_sets" and not t.startswith("refresh_dt_")]
        self.assertEqual(later, [
            "deploy_post_large_stx_settings", "deploy_post_large_stx", "seed_large_deal_billing_treatment",
            "seed_large_stx_favorites",  # custom metadata records naming price book entries; no product change
            "set_personas_org_wide_defaults", "deploy_post_personas", "recalculate_personas_sales_rep_psg",
            "create_personas_sales_rep_user", "assign_personas_sales_rep_psg", "verify_personas_org_wide_defaults",
            "grant_guided_selling_access",  # one user's license, sets and group; no product
            "deploy_post_manufacturing_settings", "deploy_post_manufacturing_core", "recalculate_permission_set_groups",
            "assign_org_access", "deploy_post_manufacturing_flows",
            # insert_mfg_dro_data changes only the products' decomposition fields, which the index
            # does not hold; the names it sends are mfg-pcm's (check_sfdmu_layering.py compares them).
            # Run on an org after its index build, it left Product Discovery's lists and search as they were.
            "apply_context_mfg", "insert_mfg_dro_data", "update_product_fulfillment_decomp_rules",
            "deploy_post_manufacturing_docgen", "fix_document_template_binaries", "activate_mfg_docgen_templates",
            # Forecast metadata and records: the plan only reads products and categories.
            "deploy_post_manufacturing_aaf_fields", "deploy_post_manufacturing_aaf_permissions",
            "deploy_post_manufacturing_aaf_dim_source", "deploy_post_manufacturing_aaf_forecast_set",
            "insert_mfg_aaf_data",
            "deploy_post_manufacturing_rebates", "insert_mfg_rebates_data",  # an account and rebate records, no product
            "assemble_and_deploy_ux", "reorder_app_launcher",
            "stamp_git_commit",  # prepare_ux: a history-only stamp, nothing the index reads
            "insert_scratch_data", "sync_pricing_data",
            "empty_recycle_bin", "deploy_post_mcp", "deploy_post_mcp_custom", "configure_mcp_servers",
            "configure_salesforce_mcp_server", "assign_permission_sets_if_present",  # MCP access rows, one user's set
            "stamp_git_commit", "wait_for_org_readiness"])
        plan = json.loads((REPO / cci["tasks"]["insert_scratch_data"]["options"]["pathtoexportjson"]
                           / "export.json").read_text())
        loaded = {re.search(r"\bFROM\s+(\w+)", o["query"], re.I).group(1)
                  for group in [plan, *plan.get("objectSets", [])] for o in group.get("objects", [])}
        self.assertEqual(loaded, {"Account", "Contact", "BillingAccount"})

    def test_a_verdict_read_from_the_probe_output_fails_at_once(self):
        # Every expected table inactive, or none readable: the next poll would say the same.
        inactive = probe(table("Price Book Entries", active=False), table("Asset Rate", active=False))
        for failing in (inactive, probe(), anon(message=None)):
            with self.subTest(failing=failing):
                with self.assertRaises(Exception):
                    self.run_task([failing, DONE_TABLES], [BUILT])
                self.assertFalse(self.logger.warning.called)

    def test_a_probe_that_does_not_compile_fails_at_once(self):
        broken = anon(compiled=False, problem="Invalid type: RLM_DecisionTableManagerController")
        with self.assertRaisesRegex(Exception, "deploy_post_build_support"):
            self.run_task([broken, DONE_TABLES], [BUILT])

    def test_a_failed_index_build_fails_at_once(self):
        failed = snapshots(log("FAILED", "2026-10-25T10:00:00.000Z", message="Catalog unavailable"))
        with self.assertRaisesRegex(Exception, "Catalog unavailable"):
            self.run_task([DONE_TABLES], [failed])

    def test_connection_errors_and_5xx_are_retried(self):
        result, calls = self.run_task(
            [_RequestException("connection reset"), DONE_TABLES, DONE_TABLES],
            [_Response("unavailable", status=503), BUILT])
        self.assertIn("elapsed_seconds", result)
        self.assertEqual(sum(u.endswith("executeAnonymous") for u in calls), 3)
        self.assertTrue(self.logger.warning.called)

    def test_a_4xx_is_not_retried(self):
        with self.assertRaisesRegex(Exception, "HTTP 401"):
            self.run_task([_Response("bad token", status=401)], [BUILT])

    def test_no_index_build_fails_after_the_grace_not_the_timeout(self):
        with self.assertRaises(Exception) as caught:
            self.run_task([DONE_TABLES] * 100, [{"snapshots": []}] * 100)
        self.assertIn("rebuild_search_index", str(caught.exception))
        self.assertNotIn("Still pending", str(caught.exception))

    def test_a_failed_check_does_not_turn_the_last_no_build_reading_into_a_failure(self):
        # One poll sees no build, then outages carry the wait past the grace; the build started meanwhile.
        outage = _Response("unavailable", status=503)
        result, _ = self.run_task([DONE_TABLES] * 10, [{"snapshots": []}, outage, outage, outage, BUILT])
        self.assertIn("elapsed_seconds", result)
        # An outage that ends with no build still fails once a check succeeds past the grace.
        with self.assertRaisesRegex(Exception, "rebuild_search_index"):
            self.run_task([DONE_TABLES] * 10, [{"snapshots": []}, outage, outage, outage, {"snapshots": []}])

    def test_tables_stale_or_not_built_with_nothing_running_fail_after_the_grace(self):
        for row in (table("Asset Rate", "Stale"), table("Asset Rate", "Stale", None, built=False)):
            with self.subTest(built=row["built"]):
                with self.assertRaises(Exception) as caught:
                    self.run_task([probe(table("Price Book Entries"), row)] * 100, [BUILT])
                self.assertIn("manage_decision_tables -o operation refresh", str(caught.exception))
                self.assertIn("Asset Rate", str(caught.exception))
                self.assertNotIn("Still pending", str(caught.exception))

    def test_a_refresh_that_starts_late_clears_the_idle_grace(self):
        # Stale and idle for a while, then the queued refresh shows as running, then finishes.
        stale = probe(table("Price Book Entries"), table("Asset Rate", "Stale"))
        running = probe(table("Price Book Entries"), table("Asset Rate", "Stale", "In Progress"))
        result, _ = self.run_task([stale] * 8 + [running] * 3 + [stale] * 8 + [DONE_TABLES], [BUILT])
        self.assertIn("elapsed_seconds", result)

    def test_a_change_in_what_is_pending_restarts_the_idle_grace(self):
        # Refreshes running between checks: each check idle, but one table finishes partway.
        both = probe(table("Price Book Entries", "Stale"), table("Asset Rate", "Stale"))
        one = probe(table("Price Book Entries"), table("Asset Rate", "Stale"))
        result, _ = self.run_task([both] * 8 + [one] * 8 + [DONE_TABLES], [BUILT])
        self.assertIn("elapsed_seconds", result)

    def test_a_timeout_on_a_failed_check_says_the_readings_are_from_earlier_checks(self):
        # Index read done while tables pended; then tables read done and the index check failed.
        pending = probe(table("Price Book Entries"), table("Asset Rate", "Stale", "In Progress"))
        with self.assertRaises(Exception) as caught:
            self.run_task([pending, DONE_TABLES], [BUILT, _Response("unavailable", status=503)],
                          timeout_seconds="30")
        self.assertIn("The last check failed", str(caught.exception))
        self.assertIn("503", str(caught.exception))

    def test_times_out_naming_only_what_is_pending(self):
        building = snapshots(log("IN_PROGRESS", None))
        with self.assertRaises(Exception) as caught:
            self.run_task([DONE_TABLES] * 10, [building] * 10, timeout_seconds="90")
        self.assertIn("Search index", str(caught.exception))
        self.assertNotIn("Decision tables", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
