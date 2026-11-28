#!/usr/bin/env python3
"""Offline checks for tasks/rlm_enable_dro_fallout_jeopardy.EnableDroFalloutJeopardy.

    python tests/test_enable_dro_fallout_jeopardy.py

No org: `requests` is replaced by a recorder. Behaviour against a real org is verified live.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tasks import rlm_enable_dro_fallout_jeopardy as mod  # noqa: E402

FALLOUT, JEOPARDY = (n for n, _ in mod.TABLES)


def resp(ok=True, body=None, status=200, text=""):
    return SimpleNamespace(ok=ok, status_code=status, text=text, json=lambda: body or {})


def make_task(wait=0):
    task = mod.EnableDroFalloutJeopardy.__new__(mod.EnableDroFalloutJeopardy)
    task.options = {"wait_seconds": wait}
    task.logger = mock.Mock()
    task.org_config = SimpleNamespace(access_token="t", instance_url="https://x")
    task.project_config = SimpleNamespace(config={"project": {"package": {"api_version": "68.0"}}})
    return task


class EnableTests(unittest.TestCase):
    def run_task(self, query_bodies, put_resp=None):
        requests = mock.Mock()
        requests.get.side_effect = [resp(body={"records": r}) for r in query_bodies]
        requests.put.return_value = put_resp or resp()
        task = make_task()
        with mock.patch.object(mod, "requests", requests), \
                mock.patch.object(mod, "project_api_version", return_value="68.0"), \
                mock.patch.object(mod.time, "sleep"):
            task._run_task()
        return requests

    def rec(self, *names):
        return [{"DeveloperName": n, "Status": "Active"} for n in names]

    def test_both_present_makes_no_put(self):
        r = self.run_task([self.rec(FALLOUT, JEOPARDY)])
        r.put.assert_not_called()

    def test_missing_both_puts_both_keys(self):
        r = self.run_task([[], self.rec(FALLOUT, JEOPARDY)])
        self.assertEqual(r.put.call_args.kwargs["json"],
                         {"values": {"DfoEnableFalloutSettings": "true", "DfoEnableJeopardySettings": "true"}})

    def test_only_missing_key_is_sent(self):
        r = self.run_task([self.rec(FALLOUT), self.rec(FALLOUT, JEOPARDY)])
        self.assertEqual(r.put.call_args.kwargs["json"], {"values": {"DfoEnableJeopardySettings": "true"}})

    def test_failed_put_raises(self):
        with self.assertRaises(Exception) as cm:
            self.run_task([[]], put_resp=resp(ok=False, status=401, text="no"))
        self.assertIn("401", str(cm.exception))

    def test_table_never_appearing_raises_naming_it(self):
        with self.assertRaises(Exception) as cm:
            self.run_task([[]] * 20)
        self.assertIn(FALLOUT, str(cm.exception))


if __name__ == "__main__":
    unittest.main()
