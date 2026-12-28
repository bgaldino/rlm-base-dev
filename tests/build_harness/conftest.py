"""Pytest bootstrap for build harness unit tests.

Ensures the repo root is on ``sys.path`` so the tests can import the harness
package as ``scripts.build_harness.harness.*`` regardless of how pytest is
invoked. Mirrors the bootstrap that ``scripts/build_harness/harness.py``
performs when run as a script.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Run as if outside any git hook, as tests/test_branch_scope.py does: an inherited GIT_DIR would aim
# the git fixtures here at the developer's repository. The gate strips these too, but the suite is
# also run directly.
for _var in [v for v in os.environ
             if v in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                      "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
                      "GIT_NAMESPACE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT")
             or v.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
    os.environ.pop(_var)

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(autouse=True)
def _no_real_cci_flag_verification(monkeypatch):
    """Runner tests mock their subprocesses; skip the real `cci project info` preflight.

    ``execution.verify_project_flags`` itself is tested directly in test_execution.py.
    """
    from scripts.build_harness.harness import scenario_runner
    from scripts.build_harness.tui import runner

    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda *_a, **_k: None)
    monkeypatch.setattr(runner, "verify_project_flags", lambda *_a, **_k: None)
