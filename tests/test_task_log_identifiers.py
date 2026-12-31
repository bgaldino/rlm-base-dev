#!/usr/bin/env python3
"""Task log lines name no org: no name, username, instance address or command line.

    python tests/test_task_log_identifiers.py

A CumulusCI org name can be a username, an email address, and a build log is kept.
Every subprocess and HTTP request is stubbed; no org is needed.
"""
import importlib
import logging
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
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
    """A module of tasks/, also after CumulusCI has emptied the ``tasks`` package's path."""
    package = sys.modules.get("tasks")
    if package is not None:
        package.__path__ = [str(REPO / "tasks")]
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
    """The lines a scratch org reaches. The load and extract commands: tests/test_sfdmu_id_lookup_wiring.py."""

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


if __name__ == "__main__":
    unittest.main()
