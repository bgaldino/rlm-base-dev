"""Pytest bootstrap for build harness unit tests.

Ensures the repo root is on ``sys.path`` so the tests can import the harness
package as ``scripts.build_harness.harness.*`` regardless of how pytest is
invoked. Mirrors the bootstrap that ``scripts/build_harness/harness.py``
performs when run as a script.
"""

from __future__ import annotations

import importlib.util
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


@pytest.fixture(scope="module", autouse=True)
def _fixture_git_config(tmp_path_factory):
    # Real Git is used for worktrees and commits. Fixture processes must never
    # invoke user hooks or start maintenance that outlives their temporary repo.
    config = tmp_path_factory.mktemp("fixture-git") / "config"
    config.write_text(
        "[user]\n name = Fixture\n email = fixture@example.invalid\n"
        "[core]\n hooksPath = /dev/null\n[commit]\n gpgSign = false\n"
        "[maintenance]\n auto = false\n[gc]\n auto = 0\n",
        encoding="utf-8",
    )
    with pytest.MonkeyPatch.context() as env:
        env.setenv("GIT_CONFIG_GLOBAL", str(config))
        env.setenv("GIT_CONFIG_NOSYSTEM", "1")
        yield


@pytest.fixture(autouse=True)
def _no_real_cci_flag_verification(monkeypatch):
    """Runner tests mock their subprocesses; skip the real `cci project info` preflight.

    ``execution.verify_project_flags`` itself is tested directly in test_execution.py.
    """
    from scripts.build_harness.harness import scenario_runner
    from scripts.build_harness.tui import runner

    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda *_a, **_k: None)
    monkeypatch.setattr(runner, "verify_project_flags", lambda *_a, **_k: None)
    # No real `sf org display` or CumulusCI keychain read either: signup records this id and
    # every task finds CumulusCI's registration bound to it. Identity tests patch these themselves.
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: STUB_ORG_ID)
    monkeypatch.setattr(runner, "display_org_id", lambda *_a, **_k: STUB_ORG_ID)
    monkeypatch.setattr(scenario_runner, "check_cci_binding", lambda *_a, **_k: (None, False))


# The Organization.Id the stubbed `sf org display` reports for every alias.
STUB_ORG_ID = "00D00000000000ZAAA"


@pytest.fixture
def cumulusci_skips_the_delete() -> list[str]:
    """A command with which CumulusCI's own code logs that it skips a delete, for an org that is a stand-in.

    In a process of its own: importing CumulusCI empties the path of this repository's `tasks` package.
    """
    if importlib.util.find_spec("cumulusci") is None:
        pytest.skip("needs CumulusCI, for its own text")
    return [sys.executable, "-c", (
        "import logging\nfrom types import SimpleNamespace\nfrom cumulusci.cli.logger import init_logger\n"
        "from cumulusci.core.config.scratch_org_config import ScratchOrgConfig\ninit_logger()\n"
        "org = SimpleNamespace(created=False, logger=logging.getLogger('cumulusci'))\n"
        "ScratchOrgConfig.delete_org(org)\n"
    )]
