#!/usr/bin/env python3
"""
Offline tests for tasks/rlm_stamp_commit.StampGitCommit, a thin wrapper over scripts/build_stamp.

    python tests/build_stamp/test_rlm_stamp_commit.py
    python -m unittest tests.build_stamp.test_rlm_stamp_commit

The git, dirty-tree, flag, XML and deploy logic lives in scripts/build_stamp and is tested in
tests/build_stamp/test_build_stamp.py. Here `collect_stamp` and `write_stamp` are faked, so the suite checks
only what the wrapper decides: the arguments it passes, the verdict log, the attempt receipt,
and when a problem is a warning or an error. CumulusCI is optional; the module's no-CumulusCI
fallback is loaded on purpose in one case. No git, no `sf`, no org.
"""
import importlib.util
import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tasks import rlm_stamp_commit as mod  # noqa: E402
from tasks.rlm_stamp_commit import StampGitCommit  # noqa: E402

PAYLOAD = {"schema": 2, "commit": "abc1234", "flow": "prepare_rlm_org", "flags": {"billing": True}}


def make_org(**overrides):
    attrs = dict(username="stamp@example.com", config_name="beta", access_token="SECRET-TOKEN")
    attrs.update(overrides)
    return SimpleNamespace(**attrs)


def make_project(custom=None, api_version="66.0", repo_root="/repo"):
    return SimpleNamespace(
        project__custom=custom,
        project__package__api_version=api_version,
        repo_root=repo_root,
    )


def make_task(options=None, org_config="default", project_config=None):
    """A StampGitCommit with the attributes BaseTask.__init__ would set, and nothing else."""
    task = StampGitCommit.__new__(StampGitCommit)
    task.options = dict(options or {})
    task.logger = logging.getLogger("test_rlm_stamp_commit")
    task.org_config = make_org() if org_config == "default" else org_config
    task.project_config = project_config or make_project(custom={"billing": True})
    return task


def result(verdict="match", diffs=None, payload=None):
    return SimpleNamespace(
        payload=dict(PAYLOAD if payload is None else payload),
        verdict=verdict,
        diffs=list(diffs or []),
        rows={"Latest": {"DeveloperName": "Latest"}, "B1_abc": {"DeveloperName": "B1_abc"}},
        record_names=["B1_abc", "Latest"],
    )


class Fakes:
    """Patches the two module calls and records how they were called."""

    def __init__(self, write_result=None, collect_exc=None, write_exc=None):
        self.stamp = object()
        self.write_result = write_result or result()
        self.collect = mock.Mock(side_effect=collect_exc, return_value=self.stamp)
        self.write = mock.Mock(side_effect=write_exc, return_value=self.write_result)
        self._patches = [
            mock.patch.object(mod, "collect_stamp", self.collect),
            mock.patch.object(mod, "write_stamp", self.write),
        ]

    def __enter__(self):
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()


class ClassContract(unittest.TestCase):
    def test_task_accepts_org_and_declares_its_options(self):
        # Without salesforce_task cci rejects --org.
        self.assertIs(StampGitCommit.salesforce_task, True)
        self.assertEqual(
            set(StampGitCommit.task_options),
            {"flow_name", "fail_on_error", "record_name", "history_only"},
        )
        for opt in StampGitCommit.task_options.values():
            self.assertFalse(opt["required"])

    def test_module_imports_without_cumulusci(self):
        # The try/except ImportError fallback: block every cumulusci module and load a
        # fresh copy under another name, so the real import above is untouched.
        blocked = {k: None for k in list(sys.modules) if k == "cumulusci" or k.startswith("cumulusci.")}
        blocked["cumulusci"] = None
        spec = importlib.util.spec_from_file_location(
            "_stamp_commit_no_cci", REPO_ROOT / "tasks" / "rlm_stamp_commit.py"
        )
        fallback = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, blocked):
            spec.loader.exec_module(fallback)
        self.assertIs(fallback.SFDXBaseTask, object)
        self.assertIs(fallback.TaskOptionsError, Exception)
        self.assertIs(fallback.StampGitCommit.keychain_class, object)


class Preconditions(unittest.TestCase):
    def test_missing_org_config_is_an_options_error(self):
        for org in (None, False):
            with self.subTest(org=org), Fakes() as fakes:
                with self.assertRaisesRegex(mod.TaskOptionsError, "No org config available"):
                    make_task(org_config=org)._run_task()
                fakes.collect.assert_not_called()

    def test_org_without_username_is_an_options_error(self):
        for username in (None, ""):
            with self.subTest(username=username), Fakes() as fakes:
                with self.assertRaisesRegex(mod.TaskOptionsError, "Org config has no username"):
                    make_task(org_config=make_org(username=username))._run_task()
                fakes.collect.assert_not_called()

    def test_a_missing_org_saves_a_failed_receipt(self):
        # The harness must report "failed", not "unverified", when nothing could be written.
        with tempfile.TemporaryDirectory() as tmp, Fakes():
            out = os.path.join(tmp, "stamp.json")
            with mock.patch.dict(os.environ, {mod.OUT_ENV: out}):
                with self.assertRaises(mod.TaskOptionsError):
                    make_task(org_config=None)._run_task()
            with open(out, encoding="utf-8") as f:
                receipt = json.load(f)
            self.assertEqual(receipt["read_back"], "failed")
            self.assertIn("No org config available", receipt["error"])


class HappyPath(unittest.TestCase):
    def run_task(self, task, **fake_kwargs):
        with Fakes(**fake_kwargs) as fakes:
            with self.assertLogs("test_rlm_stamp_commit", level="DEBUG") as logs:
                task._run_task()
        return fakes, logs.output

    def test_collect_and_write_get_the_wrapper_arguments(self):
        task = make_task({"flow_name": "prepare_rlm_org"}, project_config=make_project(
            custom={"billing": True}, api_version="v67.0", repo_root="/the/repo"))
        fakes, _ = self.run_task(task)
        args, kwargs = fakes.collect.call_args
        self.assertEqual(args, ("/the/repo", "stamp@example.com"))
        self.assertEqual(kwargs["flow"], "prepare_rlm_org")
        self.assertEqual(kwargs["custom"], {"billing": True})
        self.assertEqual(kwargs["org_shape"], "beta")
        self.assertEqual(kwargs["api_version"], "67.0")
        wargs, wkwargs = fakes.write.call_args
        self.assertEqual(wargs, (fakes.stamp, "stamp@example.com", "67.0"))
        self.assertEqual(wkwargs, {"latest": True, "record_name": None})

    def test_the_access_token_never_reaches_the_module(self):
        fakes, logs = self.run_task(make_task())
        self.assertNotIn("SECRET-TOKEN", repr(fakes.collect.call_args))
        self.assertNotIn("SECRET-TOKEN", repr(fakes.write.call_args))
        self.assertFalse(any("SECRET-TOKEN" in line for line in logs))

    def test_flow_name_defaults_to_manual(self):
        fakes, _ = self.run_task(make_task())
        self.assertEqual(fakes.collect.call_args.kwargs["flow"], "manual")

    def test_history_only_and_record_name_are_passed_through(self):
        for raw in (True, "true", "True"):
            with self.subTest(history_only=raw):
                fakes, _ = self.run_task(make_task({"history_only": raw, "record_name": "Mine"}))
                self.assertEqual(
                    fakes.write.call_args.kwargs, {"latest": False, "record_name": "Mine"}
                )
        fakes, _ = self.run_task(make_task({"history_only": "false"}))
        self.assertIs(fakes.write.call_args.kwargs["latest"], True)

    def test_logs_only_names_and_verdict(self):
        _, logs = self.run_task(make_task())
        lines = [m.split(mod.LOG_PREFIX, 1)[1] for m in logs if mod.LOG_PREFIX in m]
        self.assertEqual(lines, [" B1_abc,Latest match"])

    def test_a_match_logs_no_warning(self):
        _, logs = self.run_task(make_task())
        self.assertFalse([m for m in logs if m.startswith("WARNING")])

    def test_receipt_preserves_the_actual_write_and_read_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "stamp.json")
            with mock.patch.dict(os.environ, {mod.OUT_ENV: out}):
                self.run_task(make_task())
            with open(out, encoding="utf-8") as f:
                receipt = json.load(f)
            self.assertEqual(receipt["intended"], PAYLOAD)
            self.assertEqual(receipt["org"], result().rows["Latest"])
            self.assertEqual(receipt["history"], result().rows["B1_abc"])
            self.assertEqual(receipt["read_back"], "match")
            self.assertEqual(receipt["records"], result().record_names)

    def test_receipt_saves_a_mismatch_as_a_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "stamp.json")
            with mock.patch.dict(os.environ, {mod.OUT_ENV: out}):
                with Fakes(write_result=result("mismatch", ["Latest: record not found after deploy"])):
                    with self.assertLogs("test_rlm_stamp_commit", level="DEBUG"):
                        make_task()._run_task()
            with open(out, encoding="utf-8") as f:
                receipt = json.load(f)
            self.assertEqual(receipt["read_back"], "mismatch")
            self.assertEqual(receipt["diffs"], ["Latest: record not found after deploy"])

    def test_receipt_says_failed_when_nothing_was_written(self):
        # A refused or failed deploy must not read as "written, not read back" in the report.
        for options in ({}, {"fail_on_error": "true"}):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "stamp.json")
                with mock.patch.dict(os.environ, {mod.OUT_ENV: out}):
                    with Fakes(write_exc=mod.BuildStampError("deploy failed: boom")):
                        if options:
                            with self.assertRaises(mod.TaskOptionsError):
                                make_task(options)._run_task()
                        else:
                            with self.assertLogs("test_rlm_stamp_commit", level="WARNING"):
                                make_task(options)._run_task()
                with open(out, encoding="utf-8") as f:
                    receipt = json.load(f)
                self.assertEqual(receipt["read_back"], "failed")
                self.assertEqual(receipt["records"], [])
                self.assertIn("deploy failed: boom", receipt["error"])

    def test_history_only_ignores_an_exported_receipt_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "stamp.json"
            with mock.patch.dict(os.environ, {mod.OUT_ENV: str(out)}):
                self.run_task(make_task({"history_only": True}))
                self.assertFalse(out.exists())

    def test_no_out_file_without_the_env(self):
        env = {k: v for k, v in os.environ.items() if k != mod.OUT_ENV}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("builtins.open") as opened:
                self.run_task(make_task())
        opened.assert_not_called()


class Problems(unittest.TestCase):
    def run_task(self, options=None, **fake_kwargs):
        task = make_task(options)
        with Fakes(**fake_kwargs) as fakes:
            with self.assertLogs("test_rlm_stamp_commit", level="DEBUG") as logs:
                task._run_task()
        return fakes, logs.output

    def test_never_replaces_an_existing_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "stamp.json"
            out.write_text("previous", encoding="utf-8")
            with mock.patch.dict(os.environ, {mod.OUT_ENV: str(out)}):
                _, logs = self.run_task()
            self.assertTrue(any("could not write" in line for line in logs))
            self.assertEqual(out.read_text(encoding="utf-8"), "previous")

    def run_expecting_error(self, options=None, **fake_kwargs):
        task = make_task(options)
        with Fakes(**fake_kwargs):
            with self.assertRaises(mod.TaskOptionsError) as caught:
                task._run_task()
        return str(caught.exception)

    def test_deploy_failure_is_a_warning(self):
        _, logs = self.run_task(write_exc=mod.BuildStampError("deploy failed: boom"))
        warnings = [m for m in logs if m.startswith("WARNING")]
        self.assertEqual(len(warnings), 1)
        self.assertIn("deploy failed: boom", warnings[0])
        self.assertIn("non-fatal", warnings[0])
        self.assertFalse([m for m in logs if mod.LOG_PREFIX in m])

    def test_deploy_failure_is_an_error_with_fail_on_error(self):
        message = self.run_expecting_error(
            {"fail_on_error": "true"}, write_exc=mod.BuildStampError("deploy failed: boom")
        )
        self.assertIn("deploy failed: boom", message)

    def test_an_unexpected_exception_is_a_warning_not_a_failed_build(self):
        _, logs = self.run_task(collect_exc=AttributeError("'list' object has no attribute 'get'"))
        warnings = [m for m in logs if m.startswith("WARNING")]
        self.assertTrue([m for m in warnings if "AttributeError" in m])
        message = self.run_expecting_error(
            {"fail_on_error": True}, collect_exc=AttributeError("'list' object has no attribute 'get'")
        )
        self.assertIn("AttributeError", message)

    def test_collect_failure_follows_the_same_rule(self):
        _, logs = self.run_task(collect_exc=mod.BuildStampError("git unavailable"))
        self.assertTrue([m for m in logs if "git unavailable" in m and m.startswith("WARNING")])
        message = self.run_expecting_error(
            {"fail_on_error": True}, collect_exc=mod.BuildStampError("git unavailable")
        )
        self.assertIn("git unavailable", message)

    def test_mismatch_is_a_warning_and_the_line_is_still_logged(self):
        bad = result(verdict="mismatch", diffs=["branch: 'a' != 'b'"])
        _, logs = self.run_task(write_result=bad)
        self.assertEqual(len([m for m in logs if mod.LOG_PREFIX in m]), 1)
        warnings = [m for m in logs if m.startswith("WARNING")]
        self.assertEqual(len(warnings), 1)
        self.assertIn("branch: 'a' != 'b'", warnings[0])

    def test_mismatch_is_an_error_with_fail_on_error(self):
        bad = result(verdict="mismatch", diffs=["branch: 'a' != 'b'"])
        message = self.run_expecting_error({"fail_on_error": "true"}, write_result=bad)
        self.assertIn("branch: 'a' != 'b'", message)

    def test_unverified_read_back_warns_but_does_not_fail(self):
        _, logs = self.run_task(write_result=result(verdict="unverified"))
        warnings = [m for m in logs if m.startswith("WARNING")]
        self.assertEqual(len(warnings), 1)
        self.assertIn("unverified", warnings[0])

    def test_an_unset_api_version_warns_before_any_work(self):
        task = make_task(project_config=make_project(api_version=None))
        with Fakes() as fakes:
            with self.assertLogs("test_rlm_stamp_commit", level="DEBUG") as logs:
                task._run_task()
        fakes.collect.assert_not_called()
        fakes.write.assert_not_called()
        self.assertTrue([m for m in logs.output if "No API version" in m and m.startswith("WARNING")])
        with Fakes():
            with self.assertRaisesRegex(mod.TaskOptionsError, "No API version"):
                make_task({"fail_on_error": "true"}, project_config=make_project(api_version=None))._run_task()


if __name__ == "__main__":
    unittest.main()
