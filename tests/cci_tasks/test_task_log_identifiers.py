#!/usr/bin/env python3
"""Task log lines name no org: no name, username, instance address or command line.

    python tests/cci_tasks/test_task_log_identifiers.py

A CumulusCI org name can be a username, an email address, and a build log is kept.
Every subprocess and HTTP request is stubbed; no org is needed.
"""
import contextlib
import importlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import traceback
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

USERNAME = "someone@example.com"
ORG_NAME = "my-scratch"
HOST = "my-domain.scratch.my.salesforce.com"
INSTANCE = f"https://{HOST}"
LOGGER = "task-log-identifiers-test"


def make_task(cls, options=None, **org):
    """A task without CumulusCI's BaseTask.__init__, on a fake org."""
    task = object.__new__(cls)
    task.options = options or {}
    task.org_config = types.SimpleNamespace(
        username=USERNAME, name=ORG_NAME, scratch=True, instance_url=INSTANCE, access_token="tok", **org)
    task.project_config = types.SimpleNamespace(repo_root=".", project__package__api_version="68.0", project__package__namespace=None)
    task.logger = logging.getLogger(LOGGER)
    return task


def load(name):
    """A module of tasks/. CumulusCI empties the ``tasks`` package's path when it is first imported, so it is
    imported first: otherwise a test that loads a module of several ``tasks`` imports passes only after another."""
    importlib.import_module("cumulusci.core.config.project_config")
    sys.modules["tasks"].__path__ = [str(REPO / "tasks")]
    return importlib.import_module(f"tasks.{name}")


class LogCase(unittest.TestCase):
    def logged(self, call):
        with self.assertLogs(LOGGER, "DEBUG") as captured:
            call()
        return "\n".join(record.getMessage() for record in captured.records)

    def assert_names_no_org(self, logged):
        for identifier in (USERNAME, ORG_NAME, HOST, "--target-org", "--targetusername"):
            self.assertNotIn(identifier, logged)


def completed(*args, **_kwargs):
    return subprocess.CompletedProcess(args, 0, "{}", "")


class ApexCommandTest(LogCase):
    def test_anonymous_apex_logs_no_username_or_command(self):
        rlm_apex_file = load("rlm_apex_file")
        task = make_task(rlm_apex_file.FileBasedAnonymousApexTask, {"apex": "System.debug(1);"})
        with mock.patch.object(rlm_apex_file.subprocess, "run", completed), \
                mock.patch.object(task, "_process_apex_from_path", return_value=""), \
                mock.patch.object(task, "_check_result"):
            logged = self.logged(task._run_task)

        self.assert_names_no_org(logged)
        self.assertIn("for the target org", logged)
        self.assertIn("Running sf apex run for the target org", logged)

    def test_rule_library_retrieve_logs_no_username_or_command(self):
        rlm_bre = load("rlm_bre")
        task = make_task(rlm_bre.ExportBRE)
        failed = subprocess.CompletedProcess([], 1, "", "")
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(rlm_bre.subprocess, "run", return_value=failed) as run:

            def retrieve():
                with self.assertRaises(rlm_bre.CommandException):
                    task._do_retrieve_metadata(["Lib"], root, root, USERNAME)

            logged = self.logged(retrieve)

        self.assertIn(USERNAME, run.call_args[0][0])  # still passed on
        self.assert_names_no_org(logged)
        self.assertIn("Running sf project retrieve start for the target org", logged)


class ScriptWrapperTest(LogCase):
    def run_wrapper(self, module_name, class_name):
        module = load(module_name)
        task = make_task(getattr(module, class_name))
        ran = subprocess.CompletedProcess([], 0)
        with mock.patch.object(module.subprocess, "run", return_value=ran) as run:
            logged = self.logged(task._run_task)
        command = run.call_args[0][0]
        self.assertIn(USERNAME, command)  # still passed on
        self.assert_names_no_org(logged)
        self.assertIn("for the target org", logged)
        self.assertIn(command[1], logged)

    def test_quote_to_cash_logs_no_username_or_command(self):
        self.run_wrapper("rlm_quote_to_cash", "VerifyQuoteToCash")

    def test_workshop_fixtures_log_no_username_or_command(self):
        self.run_wrapper("rlm_workshop_fixtures", "SeedWorkshopLabFixtures")


class SfdmuTest(LogCase):
    """The lines a scratch org reaches. The load and extract commands: tests/sfdmu/test_sfdmu_id_lookup_wiring.py."""

    def task(self, class_name, options=None):
        sfdmu = load("rlm_sfdmu")
        task = make_task(getattr(sfdmu, class_name), options)
        task.accesstoken, task.instanceurl = "tok", INSTANCE
        task.targetusername = USERNAME
        return sfdmu, task

    def assert_clean(self, logged):
        self.assert_names_no_org(logged)
        self.assertIn("target org", logged)

    def test_post_load_apex_and_the_later_loads_and_extracts(self):
        sfdmu, task = self.task("TestSFDMUIdempotency")
        with tempfile.TemporaryDirectory() as plan:
            (Path(plan) / "export.json").write_text('{"objects": []}')
            (Path(plan) / "dedupe.apex").write_text("")
            task.options = {"run_after_each_load_apex": str(Path(plan) / "dedupe.apex"), "dir": plan}
            with mock.patch.object(sfdmu, "ScratchOrgConfig", types.SimpleNamespace), \
                    mock.patch.object(sfdmu.subprocess, "run", completed):
                for call in (task._run_post_load_apex_if_configured,
                             lambda: task._run_load_in(plan, strict=False),
                             lambda: task._run_extract_once(plan)):
                    self.assert_clean(self.logged(call))

    def test_the_org_is_not_named_before_the_first_load(self):
        sfdmu, task = self.task("TestSFDMUIdempotency")
        with tempfile.TemporaryDirectory() as plan, mock.patch.object(task, "_load_keychain"), \
                mock.patch.object(sfdmu, "ScratchOrgConfig", types.SimpleNamespace):
            (Path(plan) / "export.json").write_text('{"objects": []}')
            task.options = {"pathtoexportjson": plan}

            def run():
                with self.assertRaises(sfdmu.TaskOptionsError):
                    task._run_task()

            self.assert_clean(self.logged(run))


class PersonaUserTest(LogCase):
    def test_creating_a_user_logs_no_username(self):
        module = load("rlm_create_persona_user")
        task = make_task(module.CreatePersonaUser, {"definition_file": "def.json", "alias": "pers"})
        persona = {"Username": "persona@example.com", "Email": "persona@example.com",
                   "LastName": "Persona", "Alias": "pers", "profileName": "P", "generatePassword": True}
        response = mock.Mock(ok=True, status_code=201)
        response.json.return_value = {"id": "005x"}
        with mock.patch.object(module.subprocess, "run", completed), \
                mock.patch.object(module.requests, "post", return_value=response), \
                mock.patch.object(task, "_load_user_definition", return_value=persona), \
                mock.patch.object(task, "_resolve_profile_id", return_value="00ex"), \
                mock.patch.object(task, "_set_password"):
            for scratch in (True, False):
                task.org_config.scratch = scratch
                logged = self.logged(task._run_task)
                self.assert_names_no_org(logged)
                self.assertNotIn("persona@example.com", logged)
                self.assertIn("for the target org", logged)

    def test_a_rerun_that_finds_the_user_logs_no_username(self):
        module = load("rlm_create_persona_user")
        task = make_task(module.CreatePersonaUser,
                         {"definition_file": "def.json", "alias": "pers", "password": "x"})
        task.org_config.scratch = False
        found = subprocess.CompletedProcess(
            [], 0, '{"result": {"records": [{"Id": "005x", "Username": "persona@example.com"}]}}', "")
        with mock.patch.object(module.subprocess, "run", return_value=found), \
                mock.patch.object(task, "_load_user_definition",
                                  return_value={"Username": "persona@example.com"}), \
                mock.patch.object(task, "_set_password") as set_password:
            logged = self.logged(task._run_task)
        set_password.assert_called_once()
        self.assert_names_no_org(logged)
        self.assertNotIn("persona@example.com", logged)
        self.assertIn("already exists in the target org", logged)
        self.assertIn("Reset the configured password", logged)

    def test_a_configured_password_line_logs_no_username(self):
        module = load("rlm_create_persona_user")
        task = make_task(module.CreatePersonaUser, {"password": "x"})
        task.org_config.scratch = False
        response = mock.Mock(ok=True, status_code=201)
        response.json.return_value = {"id": "005x"}
        with mock.patch.object(module.requests, "post", return_value=response), \
                mock.patch.object(task, "_resolve_profile_id", return_value="00ex"), \
                mock.patch.object(task, "_set_password"):
            logged = self.logged(lambda: task._create_production_user(
                {"Username": "persona@example.com", "profileName": "P", "LastName": "P",
                 "Email": "persona@example.com", "Alias": "pers", "generatePassword": True},
                "pers", False))
        self.assertNotIn("persona@example.com", logged)
        self.assertIn("Set the configured password for the new user", logged)

    def test_a_missing_profile_is_reported_without_the_username(self):
        module = load("rlm_create_persona_user")
        task = make_task(module.CreatePersonaUser)
        with mock.patch.object(module.subprocess, "run", completed), \
                self.assertRaises(module.TaskOptionsError) as raised:
            task._resolve_profile_id("P")
        self.assertNotIn(USERNAME, str(raised.exception))


class ScratchIdentityTest(LogCase):
    def run_on(self, files):
        module = load("rlm_fix_scratch_identity")
        task = make_task(module.FixScratchOrgIdentity)
        task._raise = False
        with tempfile.TemporaryDirectory() as root:
            paths = []
            for index, text in enumerate(files):
                folder = Path(root) / str(index)
                folder.mkdir()
                paths.append(folder / f"{USERNAME}.json")
                paths[-1].write_text(text)
            with mock.patch.object(task, "_find_auth_files", return_value=paths):
                logged = self.logged(task._run_task)
        self.assert_names_no_org(logged)
        self.assertNotIn("devhub@example.com", logged)
        self.assertIn("target org", logged)
        return logged

    def test_no_line_names_the_org_or_its_dev_hub(self):
        broken = '{"isScratch": false, "devHubUsername": "devhub@example.com"}'
        self.assertIn("identity repaired", self.run_on([broken]))
        self.assertIn("already correct", self.run_on(['{"isScratch": true}']))
        self.run_on(['{"isScratch": false}'])
        self.run_on(['{"isScratch": false, "devHubUsername": "d", "isSandbox": true}'])
        self.assertIn("PARTIALLY", self.run_on([broken, "not json"]))
        self.assertIn("NOT verified", self.run_on(["not json"]))
        self.assertIn("No local SF CLI auth file", self.run_on([]))


class RestCallTest(LogCase):
    """A REST address holds the instance's host; so does a dropped connection's message."""

    URL = f"{INSTANCE}/services/data/v68.0/things"
    REFUSED = mock.Mock(ok=False, status_code=400, text="refused")
    TASKS = (
        ("rlm_refresh_decision_table", "RefreshDecisionTable", "_make_request"),
        ("rlm_sync_pricing_data", "SyncPricingData", "_make_request"),
        ("rlm_extend_stdctx", "ExtendStandardContext", "_make_request"),
        ("rlm_enable_dro_fallout_jeopardy", "EnableDroFalloutJeopardy", "_request"),
    )

    def dropped(self):
        import requests

        return requests.exceptions.ConnectionError(f"HTTPSConnectionPool(host='{HOST}', port=443): refused")

    def method_of(self, module_name, class_name, method):
        module = load(module_name)
        return module, getattr(make_task(getattr(module, class_name)), method)

    def assert_path_only(self, logged):
        self.assert_names_no_org(logged)
        self.assertIn("/services/data/v68.0/things", logged)

    def test_a_refused_request_logs_the_path(self):
        for module_name, class_name, method in self.TASKS[:3]:
            with self.subTest(module_name):
                module, send = self.method_of(module_name, class_name, method)
                with mock.patch.object(module.requests, "request", return_value=self.REFUSED):
                    self.assert_path_only(self.logged(lambda: send("get", self.URL)))

    def test_a_dropped_connection_logs_the_path_and_the_error_type(self):
        import time

        for module_name, class_name, method in (self.TASKS[0], *self.TASKS[2:]):
            with self.subTest(module_name):
                module, send = self.method_of(module_name, class_name, method)
                answered = mock.Mock(ok=True, status_code=204, text="")
                answered.json.return_value = {}
                with mock.patch.object(time, "sleep"), \
                        mock.patch.object(module.requests, "request", side_effect=[self.dropped(), answered]):
                    logged = self.logged(lambda: send("get", self.URL))
                self.assert_names_no_org(logged)
                self.assertIn("ConnectionError", logged)

    def test_the_last_network_error_is_logged_without_the_host(self):
        import time

        module, send = self.method_of(*self.TASKS[2])
        with mock.patch.object(time, "sleep"), \
                mock.patch.object(module.requests, "request", side_effect=self.dropped()):
            self.assert_path_only(self.logged(lambda: send("get", self.URL)))

    def test_a_context_service_dry_run_logs_the_path(self):
        module = load("rlm_context_service")
        task = make_task(module.ManageContextDefinition)
        self.assert_path_only(self.logged(lambda: task._make_request("post", self.URL, dry_run=True)))


class AgentTaskTest(LogCase):
    """Each agent task announces its run before the first ``sf`` call."""

    def test_the_agent_tasks_do_not_name_the_org(self):
        cases = (
            ("rlm_activate_agents", "ActivateAgents", "_activate"),
            ("rlm_deactivate_agents", "DeactivateAgents", "_deactivate"),
            ("rlm_publish_agents", "PublishAgents", "_publish_bundle"),
        )
        load("rlm_agents_common")  # before CumulusCI empties the package path
        for module_name, class_name, per_agent in cases:
            with self.subTest(module_name):
                module = load(module_name)
                task = make_task(getattr(module, class_name))
                with mock.patch.object(module, "discover_agent_bundles", return_value=["Helper"]), \
                        mock.patch.object(module, "excluded_bundles_on_disk", return_value=[]), \
                        mock.patch.object(task, per_agent) as each:
                    logged = self.logged(task._run_task)
                self.assertIn(USERNAME, each.call_args[0])  # still passed on
                self.assert_names_no_org(logged)
                self.assertIn("for the target org: Helper", logged)

    def test_the_agent_test_run_does_not_name_the_org(self):
        load("rlm_agents_common")
        module = load("rlm_test_agents")
        task = make_task(module.TestAgents)
        suite = {"name": "quoting", "label": "Quoting", "api_name_prefix": "X"}
        with mock.patch.object(task, "_resolve_suites", return_value=[suite]), \
                mock.patch.object(task, "_collect_specs", return_value=[]):

            def run():
                try:
                    task._run_task()
                except module.TaskOptionsError:
                    pass

            logged = self.logged(run)
        self.assert_names_no_org(logged)
        self.assertIn("for the target org: quoting", logged)


class AccessReportTest(LogCase):
    """The report's default folder is named after the org."""

    def test_the_report_folder_is_shown_without_the_org_name(self):
        module = load("rlm_access_report")
        task = make_task(module.ReportOrgAccess)
        report = {"counts": {}, "catalog_names_no_step_assigns": [],
                  "unnamed_available": {kind: [] for kind in module.KINDS}}
        with mock.patch.object(module, "attention", return_value=[]):
            logged = self.logged(lambda: task._log(report, None, None, Path("work/.access") / ORG_NAME))
            chosen = self.logged(lambda: task._log(report, None, None, Path("work/chosen")))
        self.assert_names_no_org(logged)
        self.assertIn(str(Path("work/.access/<org>")), logged)
        self.assertIn(str(Path("work/chosen")), chosen)


class DpeHintTest(LogCase):
    def test_the_replace_command_leaves_the_alias_to_the_reader(self):
        module = load("rlm_dpe_definition")
        task = make_task(module.DeployDpeBundle, {"path": "x.xml"})
        task.project_config.tasks = {"deploy_x": {"class_path": "tasks.rlm_dpe_definition.DeployDpeBundle",
                                                  "options": {"path": "x.xml"}}}
        hint = task._replace_command()
        self.assert_names_no_org(hint)
        self.assertIn("cci task run deploy_x --org <cci_alias> -o replace_when_different true", hint)


class MissedSinkTest(LogCase):
    """Org ids and recovery commands. A hint that needs the org prints a placeholder."""

    ORG_ID = "00Dxx0000000001"
    PLACEHOLDER = "--target-org <sf_alias_or_username>"

    def assert_hint(self, logged):
        self.assertNotIn(USERNAME, logged)
        self.assertIn(self.PLACEHOLDER, logged)

    def test_the_approval_email_folder_id_is_not_logged(self):
        module = load("rlm_create_approval_email_templates")
        task = make_task(module.CreateApprovalEmailTemplates)
        task.project_config.repo_root = str(REPO)
        with mock.patch.object(task, "_read_csv", return_value=[]), \
                mock.patch.object(task, "_get_org_id", return_value=self.ORG_ID):
            logged = self.logged(task._run_task)
        self.assertNotIn(self.ORG_ID, logged)
        self.assertIn("FolderId", logged)

    def test_the_promotion_state_file_is_shown_without_the_org_id(self):
        module = load("rlm_promotions")
        classes = [c for c in vars(module).values()
                   if isinstance(c, type) and c.__module__ == module.__name__ and hasattr(c, "_apply")]
        task = make_task(classes[0], org_id=self.ORG_ID)
        promo = {"Id": "0c9x", "IsActive": True}
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(task, "_resolve", return_value=(
                    {"name": "L"}, {"code": "P"}, {"name": "M"})), \
                mock.patch.object(task, "_other_library"):
            spath = module.state_path(str(Path(root) / "promo.json"), self.ORG_ID)
            logged = self.logged(lambda: task._apply({"name": "Sale"}, promo, [], None, False, spath))
            self.assertTrue(spath.exists())
        self.assertNotIn(self.ORG_ID, logged)
        self.assertIn(str(Path(root) / "promo.json.<org_id>.state.json"), logged)

    def test_the_pricing_restore_hint_names_no_org(self):
        module = load("rlm_repair_pricing_schedules")
        classes = [c for c in vars(module).values()
                   if isinstance(c, type) and c.__module__ == module.__name__ and hasattr(c, "_restore_hint")]
        task = make_task(classes[0])
        with mock.patch.object(task, "_pricing_state", side_effect=KeyboardInterrupt):

            def probe():
                with self.assertRaises(KeyboardInterrupt):
                    task._probe_pricing("settings", "waiting")

            self.assert_hint(self.logged(probe))

    def test_the_expression_set_inspect_command_names_no_org(self):
        module = load("rlm_deploy_expression_sets")
        task = make_task(module.DeployExpressionSets)
        task.version_check = "warn"
        task._deployed_package = b"package"
        expected = [{"definition": "Proc", "apiName": "Proc_V1", "versionNumber": 1, "status": "Active"}]
        rows = {"Proc": [{"ApiName": "Proc_V1", "VersionNumber": 1, "IsActive": True, "Rank": 1},
                         {"ApiName": "Proc_V4", "VersionNumber": 4, "IsActive": True, "Rank": 9}]}
        with mock.patch.object(module, "deployed_versions", return_value=expected), \
                mock.patch.object(task, "_org_versions", return_value=rows), \
                mock.patch.object(task, "_overlay_findings", return_value=[]):
            self.assert_hint(self.logged(task._check_versions))

    def connect_task(self):
        module = load("rlm_expression_set_connect")
        return module, make_task(module.ApplyExpressionSetOverlay)

    def test_the_relabel_command_names_no_org(self):
        _, task = self.connect_task()
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(tempfile, "tempdir", root), \
                mock.patch.object(task, "_definition_name", return_value="Proc"):
            hint = task._relabel_hint("9QAx", {"Id": "9QMv", "ApiName": "Proc_V1", "IsActive": True},
                                      {"step": "A label"}, None)
        self.assert_hint(hint)

    def test_the_health_report_restore_command_names_no_org(self):
        module, task = self.connect_task()
        with mock.patch.object(module._TaskLifecycle, "_version_state", return_value=False), \
                mock.patch.object(module._TaskLifecycle, "find_referencing_procedure_plans", return_value=[]):
            logged = self.logged(lambda: task._report_procedure_health(
                "9QAx", "9QMv", taken_down=[], version_taken_down=True))
        self.assert_hint(logged)


class AuthErrorTextTest(LogCase):
    """An OS error quotes and escapes its filename, so the path is not replaced inside it: it is left out."""

    def test_an_unreadable_auth_file_is_reported_without_the_error_filename(self):
        module = load("rlm_fix_scratch_identity")
        task = make_task(module.FixScratchOrgIdentity)
        task._raise = False
        path = Path("home") / f"{USERNAME}.json"
        denied = PermissionError(13, "Permission denied", f"C:\\sfdx\\{USERNAME}.json")
        with mock.patch.object(task, "_find_auth_files", return_value=[path]), \
                mock.patch.object(Path, "read_text", side_effect=denied):
            logged = self.logged(task._run_task)
        self.assertNotIn(USERNAME, logged)
        self.assertIn("PermissionError: Permission denied", logged)

    def test_a_file_that_is_not_json_keeps_its_reason(self):
        module = load("rlm_fix_scratch_identity")
        task = make_task(module.FixScratchOrgIdentity)
        task._raise = False
        with mock.patch.object(task, "_find_auth_files", return_value=[Path(f"{USERNAME}.json")]), \
                mock.patch.object(Path, "read_text", return_value="not json"):
            logged = self.logged(task._run_task)
        self.assertNotIn(USERNAME, logged)
        self.assertIn("JSONDecodeError: auth file is not valid JSON", logged)


class SimulationLabelTest(LogCase):
    """The label comes from the task's option: an org alias can end in ``--simulation``."""

    def announced(self, simulation):
        sfdmu = load("rlm_sfdmu")
        task = make_task(sfdmu.LoadSFDMUData, {"simulation": simulation})
        task.pathtoexportjson = "plan"
        flag = " --simulation" if simulation else ""
        with mock.patch.object(task, "_prep_runtime"), \
                mock.patch.object(task, "_get_command", return_value=f"sf --targetusername x--simulation{flag}"), \
                mock.patch.object(sfdmu.subprocess, "run", completed):
            return self.logged(task._run_task)

    def test_a_writing_load_is_not_announced_as_a_simulation(self):
        self.assertIn("Running the SFDMU load for the target org", self.announced(False))
        self.assertIn("Running the SFDMU load (simulation) for the target org", self.announced(True))


class NetworkReasonTest(LogCase):
    """A dropped connection's line keeps method, path, attempt and reason, without the host."""

    URL = f"{INSTANCE}/services/data/v68.0/things"
    REASON = "ConnectionError: HTTPSConnectionPool(host='<instance>', port=443): refused"

    def dropped(self):
        import requests

        return requests.exceptions.ConnectionError(f"HTTPSConnectionPool(host='{HOST}', port=443): refused")

    def send(self, module_name, class_name, method, outcomes, verb="get"):
        import time

        module = load(module_name)
        task = make_task(getattr(module, class_name))
        with mock.patch.object(time, "sleep"), \
                mock.patch.object(module.requests, "request", side_effect=outcomes):
            logged = self.logged(lambda: getattr(task, method)(verb, self.URL))
        self.assert_names_no_org(logged)
        return task, logged

    def test_every_retry_line_has_method_path_attempt_and_reason(self):
        answered = mock.Mock(ok=True, status_code=204, text="")
        answered.json.return_value = {}
        for case in (RestCallTest.TASKS[0], *RestCallTest.TASKS[2:]):
            with self.subTest(case[0]):
                _, logged = self.send(*case, [self.dropped(), answered])
                self.assertIn(f"GET /services/data/v68.0/things failed on attempt 1/3 ({self.REASON})", logged)

    def test_the_last_attempt_and_the_raised_error_keep_the_reason(self):
        task, logged = self.send(*RestCallTest.TASKS[2], [self.dropped()] * 3)
        self.assertIn(f"Failed GET request to /services/data/v68.0/things after 3 attempt(s): {self.REASON}", logged)
        task.context_id = "0ct"
        module = load("rlm_extend_stdctx")
        with mock.patch.object(task, "_make_request", return_value=None), \
                self.assertRaises(module.CumulusCIException) as raised:
            task._write("patch", self.URL, {}, {}, "update it")
        self.assertIn(self.REASON, str(raised.exception))
        self.assertNotIn(HOST, str(raised.exception))

    def test_a_table_that_fails_after_the_retries_is_logged_without_either(self):
        import time

        module = load("rlm_refresh_decision_table")
        task = make_task(module.RefreshDecisionTable, {"developerNames": "A_Table"})
        found = {"a_table": {"DeveloperName": "A_Table", "Status": "Active"}}
        dropped = module.requests.exceptions.ConnectionError(f"refused for {USERNAME} at {HOST}")
        task.instance_url, task.access_token = INSTANCE, "tok"
        with mock.patch.object(time, "sleep"), \
                mock.patch.object(task, "_prep_runtime"), \
                mock.patch.object(task, "_query_decision_table_statuses", return_value=found), \
                mock.patch.object(module.requests, "request", side_effect=dropped), \
                self.assertLogs(LOGGER, "DEBUG") as captured, \
                self.assertRaises(module.CommandException):
            task._run_task()
        logged = "\n".join(record.getMessage() for record in captured.records)
        self.assert_names_no_org(logged)
        self.assertIn("Exception refreshing Decision Table 'A_Table': POST /services/data/v68.0/actions/standard/"
                      "refreshDecisionTable failed: ConnectionError: refused for <username> at <instance>", logged)

    def test_a_dropped_put_is_logged_without_either(self):
        module = load("rlm_enable_dro_fallout_jeopardy")
        task = make_task(module.EnableDroFalloutJeopardy)
        active = {name: "Active" for name, _ in module.TABLES}
        dropped = module.requests.exceptions.ConnectionError(f"refused for {USERNAME} at {HOST}")
        with mock.patch.object(task, "_tables", side_effect=[{}, active]), \
                mock.patch.object(module.requests, "request", side_effect=dropped):
            logged = self.logged(task._run_task)
        self.assert_names_no_org(logged)
        self.assertIn("got no answer (ConnectionError: refused for <username> at <instance>)", logged)

    def test_a_reason_that_holds_the_username_shows_neither(self):
        import requests

        dropped = requests.exceptions.ConnectionError(f"refused for {USERNAME.upper()} at {HOST}")
        reason = "ConnectionError: refused for <username> at <instance>"
        answered = mock.Mock(ok=True, status_code=204, text="")
        answered.json.return_value = {}
        for case in (RestCallTest.TASKS[0], *RestCallTest.TASKS[2:]):
            with self.subTest(case[0]):
                _, logged = self.send(*case, [dropped, answered])
                self.assertIn(f"failed on attempt 1/3 ({reason})", logged)
                self.assertNotIn(USERNAME.upper(), logged)
        task, logged = self.send(*RestCallTest.TASKS[2], [dropped] * 3)
        self.assertIn(f"after 3 attempt(s): {reason}", logged)
        self.assertNotIn(USERNAME.upper(), logged)
        task.context_id = "0ct"
        module = load("rlm_extend_stdctx")
        with mock.patch.object(task, "_make_request", return_value=None), \
                self.assertRaises(module.CumulusCIException) as raised:
            task._write("patch", self.URL, {}, {}, "update it")
        self.assertIn(reason, str(raised.exception))
        self.assertNotIn(USERNAME.upper(), str(raised.exception))

    def test_a_username_that_ends_in_the_host_is_removed_whole(self):
        reason = load("soql_utils").network_reason(
            OSError(f"login admin@{HOST}"), self.URL, types.SimpleNamespace(username=f"admin@{HOST}"))
        self.assertEqual("OSError: login <username>", reason)

    def test_a_dropped_creation_post_keeps_the_reason_in_the_raised_error(self):
        module = load("rlm_extend_stdctx")
        task = make_task(module.ExtendStandardContext, {"developerName": "Ctx"})
        task.instance_url, task.access_token = INSTANCE, "tok"
        with mock.patch.object(module.requests, "request", side_effect=self.dropped()), \
                mock.patch.object(task, "_recover_context_id", return_value=None), \
                self.assertRaises(RuntimeError) as raised:
            self.logged(task._extend_context_definition)
        self.assertIn("connection drop", str(raised.exception))
        self.assertIn(self.REASON, str(raised.exception))
        self.assertNotIn(HOST, str(raised.exception))


class IdempotencyOrderTest(LogCase):
    """With no usable target, the task stops before it reads or rewrites the plan."""

    def test_no_usable_target_fails_before_the_plan_is_touched(self):
        sfdmu = load("rlm_sfdmu")
        for text in ("not json", '{"orgs": [{"name": "x"}], "objects": [{"query": "SELECT Id FROM Account"}]}'):
            with self.subTest(text[:8]), tempfile.TemporaryDirectory() as plan:
                export = Path(plan) / "export.json"
                export.write_text(text)
                task = make_task(sfdmu.TestSFDMUIdempotency, {"pathtoexportjson": plan})
                task.org_config.name = task.org_config.username = None
                with mock.patch.object(task, "_load_keychain"), \
                        self.assertRaises(sfdmu.TaskOptionsError):
                    task._run_task()
                self.assertEqual(export.read_text(), text)


class MalformedAddressTest(LogCase):
    BAD = "https://[bad/things"

    def test_a_dry_run_with_a_malformed_address_does_not_raise_from_the_log_line(self):
        module = load("rlm_context_service")
        task = make_task(module.ManageContextDefinition)
        logged = self.logged(lambda: task._make_request("post", self.BAD, dry_run=True))
        self.assertIn("POST <malformed address>", logged)

    def test_the_helpers_give_a_malformed_address_a_placeholder_and_do_not_raise(self):
        soql_utils = load("soql_utils")
        self.assertEqual("<malformed address>", soql_utils.url_path(self.BAD))
        # Nothing to find the host by, so none of the text is kept: requests quotes a part of such an address.
        reason = soql_utils.network_reason(OSError("Failed to parse: '[bad' is not a valid host"), self.BAD, None)
        self.assertEqual("OSError: <malformed address>", reason)

    def test_an_address_that_is_not_one_is_never_shown_and_never_raises(self):
        soql_utils = load("soql_utils")
        for address in (f"{HOST}/services/data/v68.0/things", HOST, f"///{HOST}/p", "/next", b"https://x/y", None, 7, ["x"], ""):
            with self.subTest(address=address):
                self.assertEqual("<malformed address>", soql_utils.url_path(address))
                self.assertEqual("OSError: <malformed address>",
                                 soql_utils.network_reason(OSError(f"at {HOST}"), address, None))
        # A username that is not text is still replaced, and the host next to other letters too.
        self.assertEqual("OSError: <username> failure-<instance>x",
                         soql_utils.network_reason(
                             OSError(f"7 failure-{HOST.upper()}x"), INSTANCE, types.SimpleNamespace(username=7)))

    def test_a_retry_line_for_a_malformed_address_does_not_raise(self):
        import time

        module = load("rlm_enable_dro_fallout_jeopardy")  # does not check the address before it sends
        task = make_task(module.EnableDroFalloutJeopardy)
        answered = mock.Mock(ok=True, status_code=204, text="")
        answered.json.return_value = {}
        dropped = module.requests.exceptions.ConnectionError(f"no route to {self.BAD}")
        with mock.patch.object(time, "sleep"), \
                mock.patch.object(module.requests, "request", side_effect=[dropped, answered]):
            logged = self.logged(lambda: task._request("get", self.BAD))
        self.assertIn("GET <malformed address> failed on attempt 1/3 (ConnectionError: <malformed address>)", logged)
        self.assertNotIn("bad", logged)


class ContextRequestRaisedTest(LogCase):
    """What the context service task raises for a real request is logged by its callers: no host in it."""

    PATH = "/services/data/v68.0/things"

    def task(self):
        module = load("rlm_context_service")
        task = make_task(module.ManageContextDefinition)
        task.instance_url, task.api_version, task.access_token = INSTANCE, "68.0", "tok"
        return module, task

    def raised(self, **answer):
        module, task = self.task()
        with mock.patch.object(module.requests, "request", **answer), \
                self.assertRaises(module.ContextRequestRefused) as caught:
            task._make_request("get", RestCallTest.URL)
        self.assert_names_no_org(str(caught.exception))
        return str(caught.exception)

    def test_a_dropped_connection_raises_the_path_and_the_cleaned_reason(self):
        message = self.raised(side_effect=RestCallTest.dropped(self))
        self.assertEqual(
            f"GET {self.PATH} failed: ConnectionError: HTTPSConnectionPool(host='<instance>', port=443): refused",
            message)

    def test_a_dropped_connection_on_a_task_without_an_org_still_raises_the_refusal(self):
        module, task = self.task()
        del task.org_config
        with mock.patch.object(module.requests, "request", side_effect=RestCallTest.dropped(self)), \
                self.assertRaises(module.ContextRequestRefused) as caught:
            task._make_request("get", RestCallTest.URL)
        self.assertNotIn(HOST, str(caught.exception))

    def test_a_dropped_connection_that_names_the_user_raises_neither_name(self):
        import requests

        dropped = requests.exceptions.ConnectionError(f"{USERNAME.upper()} at {HOST}:443")
        self.assertEqual(f"GET {self.PATH} failed: ConnectionError: <username> at <instance>:443",
                         self.raised(side_effect=dropped))

    def test_a_refusal_raises_the_path(self):
        self.assertEqual(f"GET {self.PATH} was refused (HTTP 400): refused", self.raised(return_value=RestCallTest.REFUSED))

    def test_the_warning_before_the_direct_lookup_names_no_org(self):
        module, task = self.task()
        with mock.patch.object(module.requests, "request", side_effect=RestCallTest.dropped(self)), \
                mock.patch.object(task, "_resolve_context_definition_id_fallback", return_value="0ct"):
            logged = self.logged(lambda: task._resolve_context_definition_id("Ctx"))
        self.assert_names_no_org(logged)
        self.assertIn("Cannot list context definitions; looking up 'Ctx' directly. "
                      "GET /services/data/v68.0/connect/context-definitions failed: ConnectionError", logged)

    def test_an_answer_without_the_linked_definitions_raises_the_path(self):
        module, task = self.task()
        with mock.patch.object(task, "_make_request", return_value={}), \
                self.assertRaises(module.ContextRequestRefused) as caught:
            task._warn_linked_transformations("0ctX")
        self.assert_names_no_org(str(caught.exception))
        self.assertIn("GET /services/data/v68.0/connect/context-definitions/0ctX/context-transformations answered",
                      str(caught.exception))


class OrgAnswerCleanerTest(LogCase):
    """`without_org`: the values this org is known by, as exact substrings. Probes from two outside reads."""

    ORG_ID = "00Dxx0000000001AAA"

    def clean(self, text, url=None, **org):
        known = types.SimpleNamespace(**{"username": USERNAME, "instance_url": INSTANCE, "org_id": self.ORG_ID, **org})
        return load("soql_utils").without_org(text, known, url)

    def test_the_host_is_replaced_next_to_any_character(self):
        for before, after in (("a", ""), ("7", ""), ("-", ""), ("", "a"), ("", "1"), ("", "-problem"), ("a.", ".more"),
                              ("https://", ":8443/p"), ("", "."), ("\\n", ""), ("failure-", "x")):
            with self.subTest(before=before, after=after):
                self.assertEqual(f"{before}<instance>{after}", self.clean(f"{before}{HOST}{after}"))
                self.assertEqual(f"{before}<instance>{after}", self.clean(f"{before}{HOST.upper()}{after}"))

    def test_a_host_of_one_label_leaves_ordinary_words_alone(self):
        self.assertEqual("a test of the testing", self.clean("a test of the testing", instance_url="https://test"))

    def test_the_username_and_both_lengths_of_the_org_id_are_replaced(self):
        self.assertEqual("x<username>x <org_id> <org_id>.",
                         self.clean(f"x{USERNAME.upper()}x {self.ORG_ID} {self.ORG_ID[:15]}."))

    def test_a_username_that_ends_in_the_host_is_replaced_whole(self):
        self.assertEqual("login <username>", self.clean(f"login admin@{HOST}", username=f"admin@{HOST}"))

    def test_the_address_a_task_was_given_counts_beside_the_orgs_own(self):
        other = "other-domain.my.salesforce.com"
        self.assertEqual("<instance> <instance>", self.clean(f"{other} {HOST}", f"https://{other}/services"))

    def test_an_answer_that_is_not_text_is_cleaned_as_it_prints(self):
        self.assertEqual("{'url': '<instance>'}", self.clean({"url": HOST}))

    def test_an_org_that_cannot_be_read_never_takes_over_the_failure(self):
        class Unreadable:
            instance_url = INSTANCE

            @property
            def username(self):
                raise RuntimeError("no username")

        without_org = load("soql_utils").without_org
        self.assertEqual("at <instance>", without_org(f"at {HOST}", Unreadable()))
        self.assertEqual("at <instance>", without_org(f"at {HOST}", None, INSTANCE))
        self.assertEqual("refused", without_org("refused", None))


class OrgAnswerSinkTest(LogCase):
    """Every place of the five REST tasks that prints what the org answered."""

    URL = f"{INSTANCE}/services/data/v68.0/things"
    ORG_ID = "00Dxx0000000001AAA"
    ECHO = f"see {HOST} as {USERNAME} in {ORG_ID}"
    CLEAN = "see <instance> as <username> in <org_id>"

    def task(self, module_name, class_name, options=None):
        module = load(module_name)
        task = make_task(getattr(module, class_name), options, org_id=self.ORG_ID)
        task.instance_url, task.access_token, task.api_version = INSTANCE, "tok", "68.0"
        return module, task

    def answer(self, status=200, body=None, text=None):
        """A response: `body` as JSON, or `text` that is not JSON."""
        import requests

        response = requests.Response()
        response.status_code = status
        response._content = (json.dumps(body) if text is None else text).encode()
        return response

    def assert_clean(self, text, expected=None):
        self.assert_names_no_org(text)
        self.assertNotIn(self.ORG_ID[:15], text)
        self.assertIn(expected or self.CLEAN, text)

    def raised(self, kind, call):
        with self.assertRaises(kind) as caught:
            call()
        return str(caught.exception)

    def test_a_refused_request_logs_the_cleaned_answer(self):
        for name, cls, method in RestCallTest.TASKS[:3]:
            with self.subTest(name):
                module, task = self.task(name, cls)
                with mock.patch.object(module.requests, "request", return_value=self.answer(403, text=self.ECHO)):
                    self.assert_clean(self.logged(lambda: getattr(task, method)("get", self.URL)))

    def test_the_dro_query_and_put_refusals_are_cleaned(self):
        module, task = self.task("rlm_enable_dro_fallout_jeopardy", "EnableDroFalloutJeopardy")
        refused = self.answer(403, text=self.ECHO)
        with mock.patch.object(module.requests, "request", return_value=refused):
            self.assert_clean(self.raised(module.CommandException, lambda: task._tables("68.0")))
            with mock.patch.object(task, "_tables", return_value={}):
                self.assert_clean(self.raised(module.CommandException, task._run_task))

    def test_a_context_refusal_is_cleaned_and_keeps_the_raw_answer_for_decisions(self):
        module, task = self.task("rlm_context_service", "ManageContextDefinition")
        for answer in (self.answer(403, text=self.ECHO), self.answer(text=self.ECHO),
                       self.answer(body={"isSuccess": False, "message": self.ECHO})):
            with self.subTest(answer.text), mock.patch.object(module.requests, "request", return_value=answer), \
                    self.assertRaises(module.ContextRequestRefused) as caught:
                task._make_request("get", self.URL)
            self.assert_clean(str(caught.exception))
            self.assertEqual(answer.text, caught.exception.text)

    def test_the_context_tasks_other_answers_are_cleaned(self):
        module, task = self.task("rlm_context_service", "ManageContextDefinition")
        refused = module.ContextRequestRefused
        with mock.patch.object(task, "_make_request", return_value={"detail": self.ECHO}):
            self.assert_clean(self.logged(lambda: task._create_context_definition_record({"developerName": "Ctx"}, False)))
            self.assert_clean(self.raised(refused, lambda: task._resolve_context_definition_id_fallback("Ctx")))
            self.assert_clean(self.raised(refused, lambda: task._warn_linked_transformations("0ctX")))
        self.assert_clean(self.raised(refused, lambda: task._created_id({"detail": self.ECHO}, "link", "a")))

    def test_a_refresh_the_org_reports_as_failed_is_cleaned(self):
        for error in ({"message": self.ECHO}, self.ECHO):
            with self.subTest(type(error).__name__):
                _, task = self.task("rlm_refresh_decision_table", "RefreshDecisionTable")
                result = [{"isSuccess": False, "errors": [error]}]
                with mock.patch.object(task, "_make_request", return_value=result):
                    logged = self.logged(lambda: self.assertFalse(task._refresh_decision_table("A_Table", False)))
                self.assert_clean(logged, f"Error: {self.CLEAN}")
                self.assertIn("Content of response: [{'isSuccess': False", logged)

    def test_a_preview_is_cleaned_before_it_is_cut(self):
        module, task = self.task("rlm_extend_stdctx", "ExtendStandardContext")
        for identifier in (HOST, USERNAME, self.ORG_ID):
            with self.subTest(identifier):
                text = "x" * (201 - len(identifier)) + identifier  # its last character is the 201st
                with mock.patch.object(module.requests, "request", return_value=self.answer(text=text)):
                    logged = self.logged(lambda: task._make_request("get", self.URL))
                self.assertNotIn(identifier[:-1], logged)
                self.assertIn("Non-JSON response body on 200", logged)

    def test_a_refused_creation_is_cleaned_in_the_error_the_wrapper_logs_again(self):
        module, task = self.task("rlm_extend_stdctx", "ExtendStandardContext", {"developerName": "Ctx"})
        body = json.dumps([{"errorCode": "INVALID_INPUT", "message": self.ECHO}])
        with mock.patch.object(module.requests, "request", return_value=self.answer(403, text=body)):
            caught = []
            logged = self.logged(lambda: caught.append(self.raised(RuntimeError, task._extend_context_definition)))
        self.assert_clean(logged)
        self.assert_clean(caught[0])
        self.assertEqual(body, task._last_response_body)  # the error codes are read from the raw answer

        wrapper = make_task(module.ExtendContextDefinitionsConcurrent, org_id=self.ORG_ID)
        wrapper._max_workers = None
        failing = mock.Mock(side_effect=RuntimeError(caught[0]))
        with mock.patch.object(wrapper, "_enabled_steps", return_value=["create"]), \
                mock.patch.object(wrapper, "_build_task", return_value=failing):
            lines = self.logged(lambda: self.assert_clean(self.raised(module.CumulusCIException, wrapper._run_task)))
        self.assert_clean(lines)
        self.assertIn("[create] failed", lines)

    def test_a_write_the_org_reports_as_failed_is_cleaned(self):
        module, task = self.task("rlm_extend_stdctx", "ExtendStandardContext")
        task.context_id = "0ct"
        with mock.patch.object(task, "_make_request", return_value={"isSuccess": False, "errors": [self.ECHO]}):
            self.assert_clean(self.raised(module.CumulusCIException,
                                          lambda: task._write("patch", self.URL, {}, {}, "update it")))


class UnreadableAddressTest(LogCase):
    """The two REST helpers check the address before they build a request; a programming error stays itself.

    NETRC names an empty synthetic file, so no real one is read: with one, requests raises a plain ValueError for a
    malformed address.
    """

    HELPERS = (("rlm_context_service", "ManageContextDefinition", "ContextRequestRefused"),
               ("rlm_refresh_decision_table", "RefreshDecisionTable", "CommandException"))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        netrc = Path(folder.name) / "netrc"
        netrc.write_text("")
        environ = mock.patch.dict(os.environ, {"NETRC": str(netrc)})
        environ.start()
        self.addCleanup(environ.stop)

    def test_a_malformed_address_is_the_tasks_own_error_before_any_request(self):
        for module_name, class_name, kind in self.HELPERS:
            with self.subTest(module_name):
                module = load(module_name)
                task = make_task(getattr(module, class_name))
                with mock.patch.object(module.requests, "request") as request, \
                        self.assertRaises(getattr(module, kind)) as raised:
                    task._make_request("get", "https://[bad/things")
                request.assert_not_called()
                self.assertEqual("GET <malformed address> failed: the address cannot be read", str(raised.exception))

    def test_an_address_requests_refuses_or_cannot_reach_is_raised_without_the_host(self):
        dropped = f"HTTPSConnectionPool(host='{HOST}', port=443): refused"
        failures = ((f"{INSTANCE}:abc/services/data", False), (f"//{HOST}/services/data", False),
                    (RestCallTest.URL, True))
        for module_name, class_name, kind in self.HELPERS:
            for url, drop in failures:
                with self.subTest(module_name, url=url):
                    module = load(module_name)
                    task = make_task(getattr(module, class_name))
                    patches = [mock.patch.object(module.time, "sleep")] if hasattr(module, "time") else []
                    sent = mock.Mock(side_effect=module.requests.ConnectionError(dropped) if drop
                                     else module.requests.request)
                    patches.append(mock.patch.object(module.requests, "request", sent))
                    with contextlib.ExitStack() as stack:
                        for patch in patches:
                            stack.enter_context(patch)
                        raised = self.assertRaises(getattr(module, kind))
                        with raised:
                            task._make_request("get", url)
                    shown = "".join(traceback.format_exception(raised.exception))
                    self.assertIn("GET ", str(raised.exception))
                    self.assertIn(" failed: ", str(raised.exception))
                    self.assertNotIn(HOST, shown)
                    # Only a dropped connection is tried again; an address requests refuses is not.
                    retried = drop and module_name == "rlm_refresh_decision_table"
                    self.assertEqual(module.CONNECTION_ATTEMPTS if retried else 1, sent.call_count)

    def test_an_error_in_the_request_itself_is_not_a_refusal(self):
        for module_name, class_name, _ in self.HELPERS:
            with self.subTest(module_name):
                module = load(module_name)
                task = make_task(getattr(module, class_name))
                with mock.patch.object(module.requests.Session, "send", side_effect=AssertionError("sent")), \
                        self.assertRaises(ValueError) as raised:
                    task._make_request("get", RestCallTest.URL, params=[("bad",)])
                self.assertIs(ValueError, type(raised.exception))

    def test_the_context_lookup_does_not_swallow_an_error_in_the_request(self):
        module, task = ContextRequestRaisedTest.task(self)
        found = mock.Mock(ok=True, status_code=200, text="{}")
        found.json.return_value = {"contextDefinitionId": "0ctX"}
        with mock.patch.object(module.requests, "request", side_effect=[ValueError("a bug"), found]), \
                self.assertRaisesRegex(ValueError, "a bug"):
            task._resolve_context_definition_id("Ctx")


class PromotionStateMessageTest(LogCase):
    """A raised message names the state file without the org id in its name, and so does its traceback."""

    ORG_ID = "00Dxx0000000001AAA"
    NOTHING = {"deactivated": [], "activated": False}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.module = load("rlm_promotions")
        self.task = make_task(self.module.ManagePromotions, org_id=self.ORG_ID)
        self.name_state_file("promo.json")

    def name_state_file(self, definition):
        self.path = self.module.state_path(str(self.folder / definition), self.ORG_ID)
        self.shown = str(self.folder / f"{definition}.<org_id>.state.json")

    def apply(self):
        with mock.patch.object(self.task, "_resolve", return_value=({"name": "L"}, {"code": "P"}, {"name": "M"})), \
                mock.patch.object(self.task, "_other_library"):
            self.task._apply({"name": "Sale"}, {"Id": "0c9x", "IsActive": True}, [], None, False, self.path)

    def revert(self, reactivate=None, active=True):
        self.task._revert({"name": "Sale"}, {"Id": "0c9x", "IsActive": active}, self.path, reactivate, False, None, False)

    def assert_message(self, call, reason):
        with self.assertRaises(self.module.CommandException) as raised:
            call()
        self.assertNotIn(self.ORG_ID, "".join(traceback.format_exception(raised.exception)))
        self.assertIn(self.shown, str(raised.exception))
        self.assertIn(reason, str(raised.exception))

    def test_an_unreadable_state_file(self):
        self.path.write_text("{not json")
        self.assert_message(self.revert, "is unreadable")

    def test_a_folder_in_the_place_of_the_file_is_read(self):
        self.path.mkdir()
        self.assert_message(self.revert, "Is a directory")

    def test_a_folder_in_the_place_of_the_file_is_written(self):
        self.path.mkdir()
        with mock.patch.object(self.module, "state_for", return_value=dict(self.NOTHING, activated=True)):
            self.assert_message(self.apply, "Is a directory")
            self.assert_message(lambda: self.revert(active=False), "Is a directory")

    def test_a_name_that_the_suffix_makes_too_long(self):
        self.name_state_file("d" * 235)
        self.assert_message(self.revert, "File name too long")

    def test_a_state_file_of_another_promotion(self):
        self.path.write_text(json.dumps(dict(self.NOTHING, promotion="Other")))
        self.assert_message(self.revert, "belongs to promotion 'Other'")

    def test_a_revert_without_or_against_the_record(self):
        self.assert_message(self.revert, "No state file")
        self.path.write_text(json.dumps({"promotion": "Sale", "deactivated": ["Old"], "activated": True}))
        self.assert_message(lambda: self.revert("Old"), "records an apply")

    def test_only_the_org_id_is_replaced_in_the_name(self):
        self.name_state_file("x.backup.state.json")
        self.assert_message(self.revert, "No state file")


class AccessReportRaisedTest(LogCase):
    """The errors that point at report.json name the folder without the org."""

    def raised(self, options, counts, problems, kind):
        module = load("rlm_access_report")
        task = make_task(module.ReportOrgAccess, options, org_type="Developer Edition")
        task.project_config = types.SimpleNamespace(repo_root=str(REPO), project__custom={}, config={})
        report = {"counts": counts}
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(module, "read_catalog", return_value=({}, {})), \
                mock.patch.object(module, "collect_intent", return_value=[]), \
                mock.patch.object(module, "build_report", return_value=report), \
                mock.patch.object(module, "attention", return_value=problems), \
                mock.patch.object(task, "_snapshot", return_value={}), \
                mock.patch.object(task, "_log"):
            task.options["output_dir"] = str(Path(root) / ORG_NAME)
            with self.assertRaises(kind) as raised:
                task._run_task()
        message = str(raised.exception)
        self.assertNotIn(ORG_NAME, message)
        self.assertIn(str(Path(root) / "<org>"), message)

    def test_a_refused_baseline_and_a_strict_failure(self):
        module = load("rlm_access_report")
        self.raised({"write_baseline": "config/access_baselines/log-test.json"}, {"undetermined": 1}, [], module.TaskOptionsError)
        self.raised({"strict": True}, {}, ["x"], module.CommandException)


if __name__ == "__main__":
    unittest.main()
