#!/usr/bin/env python3
"""validate_setup's Robot and urllib3 auto-fixes install with `pipx runpip`, never `pipx inject`.

pipx 1.21+ refuses an inject that breaks CumulusCI's own requirements (CCI 4.11.0 declares
selenium<4 and SeleniumLibrary<6, which robot/requirements.txt raises), and a recorded injection
is pinned at its installed version through every later `pipx upgrade`. This asserts the argv the
two auto-fixes hand to subprocess.run, with subprocess mocked: no pipx, pip or network.

Run with: python tests/toolchain/test_validate_setup_pipx.py
"""
import logging
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from tasks import rlm_validate_setup  # noqa: E402
from tasks.rlm_validate_setup import MIN_URLLIB3_STR, ValidateSetup  # noqa: E402


class ValidateSetupPipx(unittest.TestCase):
    def setUp(self):
        self.task = object.__new__(ValidateSetup)
        self.task.logger = logging.getLogger("validate_setup_pipx_test")
        self.task._robot_deps_attempted = False
        self.task._robot_deps_fixed = False
        patcher = mock.patch.object(rlm_validate_setup.subprocess, "run",
                                    return_value=subprocess.CompletedProcess([], 0, "", ""))
        self.run = patcher.start()
        self.addCleanup(patcher.stop)

    def argv(self):
        self.assertEqual(self.run.call_count, 1)
        return self.run.call_args.args[0]

    def test_robot_deps_go_in_through_the_venvs_pip(self):
        self.assertTrue(self.task._install_robot_deps())
        self.assertEqual(self.argv(), ["pipx", "runpip", "cumulusci", "install", "-r",
                                       str(REPO / "robot" / "requirements.txt")])

    def test_urllib3_goes_in_through_the_venvs_pip(self):
        self.task._fix_urllib3("urllib3", old_ver="1.26.0")
        self.assertEqual(self.argv(), ["pipx", "runpip", "cumulusci", "install",
                                       f"urllib3>={MIN_URLLIB3_STR}"])

    def test_pipx_inject_appears_only_where_the_task_explains_why_it_is_not_used(self):
        # Any other mention would be advice or a command, wherever it sits in a hint.
        source = Path(rlm_validate_setup.__file__).read_text(encoding="utf-8")
        lines = [ln.strip() for ln in source.splitlines() if "pipx inject" in ln]
        self.assertEqual(lines, [
            "via pipx runpip (auto_fix_urllib3, off by default). Not pipx inject: pipx",
            "The venv's own pip, not ``pipx inject``: pipx 1.21+ refuses an inject that breaks",
        ])


if __name__ == "__main__":
    unittest.main()
