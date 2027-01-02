#!/usr/bin/env python3
"""Offline checks for tasks/rlm_enable_dro_fallout_jeopardy.EnableDroFalloutJeopardy.

    python tests/cci_tasks/test_enable_dro_fallout_jeopardy.py

No org: `requests` is replaced by a recorder. Behaviour against a real org is verified live.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from tasks import rlm_enable_dro_fallout_jeopardy as mod  # noqa: E402

FALLOUT, JEOPARDY = (n for n, _ in mod.TABLES)


def resp(ok=True, body=None, status=200, text=""):
    return SimpleNamespace(ok=ok, status_code=status, text=text, json=lambda: body or {})


def make_task(wait=5):
    task = mod.EnableDroFalloutJeopardy.__new__(mod.EnableDroFalloutJeopardy)
    task.options = {"wait_seconds": wait}
    task.logger = mock.Mock()
    task.org_config = SimpleNamespace(access_token="t", instance_url="https://x", username="user@example.invalid")
    task.project_config = SimpleNamespace(config={"project": {"package": {"api_version": "68.0"}}})
    return task


class EnableTests(unittest.TestCase):
    def run_task(self, query_bodies, put_resp=None):
        requests = mock.Mock()
        requests.exceptions.ConnectionError = ConnectionError
        requests.exceptions.Timeout = TimeoutError
        calls = {"get": iter([resp(body={"records": r}) for r in query_bodies])}

        def request(method, url, **kw):
            return next(calls["get"]) if method == "get" else (put_resp or resp())

        requests.request.side_effect = request
        task = make_task()
        clock = iter(range(0, 1000))  # each time.time() call advances one second
        with mock.patch.object(mod, "requests", requests), \
                mock.patch.object(mod, "project_api_version", return_value="68.0"), \
                mock.patch.object(mod.time, "time", side_effect=lambda: next(clock)), \
                mock.patch.object(mod.time, "sleep"):
            self.task = task
            task._run_task()
        return requests

    def puts(self, r):
        return [c for c in r.request.call_args_list if c.args[0] == "put"]

    def rec(self, *names):
        return [{"DeveloperName": n, "Status": "Active"} for n in names]

    def test_both_present_makes_no_put(self):
        r = self.run_task([self.rec(FALLOUT, JEOPARDY)])
        self.assertEqual(self.puts(r), [])

    def test_missing_both_puts_both_keys(self):
        r = self.run_task([[], self.rec(FALLOUT, JEOPARDY)])
        self.assertEqual(self.puts(r)[-1].kwargs["json"],
                         {"values": {"DfoEnableFalloutSettings": "true", "DfoEnableJeopardySettings": "true"}})

    def test_only_missing_key_is_sent(self):
        r = self.run_task([self.rec(FALLOUT), self.rec(FALLOUT, JEOPARDY)])
        self.assertEqual(self.puts(r)[-1].kwargs["json"], {"values": {"DfoEnableJeopardySettings": "true"}})

    def test_failed_put_raises(self):
        with self.assertRaises(Exception) as cm:
            self.run_task([[]], put_resp=resp(ok=False, status=401, text="no"))
        self.assertIn("401", str(cm.exception))

    def test_table_never_appearing_raises_naming_it(self):
        with self.assertRaises(Exception) as cm:
            self.run_task([[]] + [[]] * 20)
        self.assertIn(FALLOUT, str(cm.exception))

    def test_draft_then_active_waits_for_active(self):
        draft = [{"DeveloperName": n, "Status": "Draft"} for n in (FALLOUT, JEOPARDY)]
        r = self.run_task([[], draft, self.rec(FALLOUT, JEOPARDY)])
        self.assertEqual(len(self.puts(r)), 1)
        self.assertEqual(sum(1 for c in r.request.call_args_list if c.args[0] == "get"), 3)

    def test_never_active_raises_naming_table_and_status(self):
        draft = [{"DeveloperName": n, "Status": "Draft"} for n in (FALLOUT, JEOPARDY)]
        with self.assertRaises(Exception) as cm:
            self.run_task([[]] + [draft] * 20)
        msg = str(cm.exception)
        self.assertIn("succeeded", msg)
        self.assertIn(f"{FALLOUT} (Draft)", msg)
        self.assertIn(f"{JEOPARDY} (Draft)", msg)

    def test_existing_draft_warns_and_is_not_recreated(self):
        r = self.run_task([[{"DeveloperName": FALLOUT, "Status": "Draft"}, *self.rec(JEOPARDY)]])
        self.assertEqual(self.puts(r), [])
        self.assertIn(FALLOUT, str(self.task.logger.warning.call_args))

    def test_only_created_tables_are_logged_created(self):
        self.run_task([self.rec(FALLOUT), self.rec(FALLOUT, JEOPARDY)])
        created = [c.args[1] for c in self.task.logger.info.call_args_list if c.args[0].endswith("created (%s)")]
        self.assertEqual(created, [JEOPARDY])

    def test_bad_wait_seconds_refused_by_name(self):
        task = make_task(wait="soon")
        with mock.patch.object(mod, "project_api_version", return_value="68.0"):
            with self.assertRaises(Exception) as cm:
                task._run_task()
        self.assertIn("wait_seconds", str(cm.exception))


class RequestTests(unittest.TestCase):
    def run_with(self, side_effect, put_side_effect=None):
        requests = mock.Mock()
        requests.exceptions.ConnectionError = ConnectionError
        requests.exceptions.Timeout = TimeoutError
        requests.request.side_effect = side_effect
        task = make_task()
        sleep = mock.Mock()
        with mock.patch.object(mod, "requests", requests), \
                mock.patch.object(mod, "project_api_version", return_value="68.0"), \
                mock.patch.object(mod.time, "sleep", sleep):
            return task, requests, sleep

    def test_connection_error_once_then_success(self):
        task, requests, sleep = self.run_with(
            [ConnectionError("drop"), resp(body={"records": [{"DeveloperName": n, "Status": "Active"} for n in (FALLOUT, JEOPARDY)]})])
        with mock.patch.object(mod, "requests", requests), mock.patch.object(mod.time, "sleep", sleep), \
                mock.patch.object(mod, "project_api_version", return_value="68.0"):
            task._run_task()
        self.assertEqual(requests.request.call_count, 2)
        sleep.assert_called_once()
        task.logger.warning.assert_called_once()
        self.assertIn("retrying", task.logger.warning.call_args.args[0])

    def test_connection_error_three_times_propagates(self):
        task, requests, sleep = self.run_with([ConnectionError("drop")] * 3)
        with mock.patch.object(mod, "requests", requests), mock.patch.object(mod.time, "sleep", sleep), \
                mock.patch.object(mod, "project_api_version", return_value="68.0"):
            with self.assertRaises(ConnectionError):
                task._run_task()
        self.assertEqual(requests.request.call_count, mod.CONNECTION_ATTEMPTS)

    def test_failed_query_raises_and_makes_no_put(self):
        task, requests, sleep = self.run_with([resp(ok=False, status=500, text="boom")])
        with mock.patch.object(mod, "requests", requests), mock.patch.object(mod.time, "sleep", sleep), \
                mock.patch.object(mod, "project_api_version", return_value="68.0"):
            with self.assertRaises(Exception) as cm:
                task._run_task()
        self.assertIn("500", str(cm.exception))
        self.assertEqual([c for c in requests.request.call_args_list if c.args[0] == "put"], [])

    def _put_drops(self, exc, get_bodies):
        active = [{"DeveloperName": n, "Status": "Active"} for n in (FALLOUT, JEOPARDY)]
        gets = iter([resp(body={"records": r}) for r in get_bodies(active)])
        puts = []

        def effect(method, url, **kw):
            if method == "get":
                return next(gets)
            puts.append(1)
            raise exc
        task, requests, sleep = self.run_with(effect)
        clock = iter(range(0, 1000))
        with mock.patch.object(mod, "requests", requests), mock.patch.object(mod.time, "sleep", sleep), \
                mock.patch.object(mod.time, "time", side_effect=lambda: next(clock)), \
                mock.patch.object(mod, "project_api_version", return_value="68.0"):
            try:
                task._run_task()
                error = None
            except Exception as e:  # noqa: BLE001
                error = e
        return task, puts, error

    def test_put_timeout_is_not_resent_and_poll_decides_success(self):
        task, puts, error = self._put_drops(TimeoutError("read timed out"), lambda a: [[], a])
        self.assertEqual(len(puts), 1)
        self.assertIsNone(error)
        task.logger.warning.assert_called_once()

    def test_put_connection_drop_is_not_resent_and_poll_decides_success(self):
        task, puts, error = self._put_drops(ConnectionError("Connection aborted."), lambda a: [[], a])
        self.assertEqual(len(puts), 1)
        self.assertIsNone(error)

    def test_put_drop_with_tables_never_active_raises_timeout_error(self):
        task, puts, error = self._put_drops(ConnectionError("Connection aborted."), lambda a: [[]] * 30)
        self.assertEqual(len(puts), 1)
        self.assertIn("not Active within", str(error))
        self.assertIn("got no answer", str(error))
        self.assertIn(FALLOUT, str(error))


if __name__ == "__main__":
    unittest.main()
