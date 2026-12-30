"""Small, real Git repositories with private per-test working trees."""

import json
import os
import shutil
import subprocess

import pytest


@pytest.fixture(scope="module")
def git():
    def run(root, *args):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                   GIT_AUTHOR_EMAIL="fixture@example.invalid", GIT_COMMITTER_EMAIL="fixture@example.invalid")
        return subprocess.check_output(
            ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "commit.gpgSign=false",
             "-c", "maintenance.auto=false", "-c", "gc.auto=0", *args],
            cwd=root, text=True, env=env,
        ).strip()

    return run


@pytest.fixture(scope="module")
def commit_fixture(git):
    def commit(root):
        git(root, "init", "-q", "-b", "main")
        git(root, "add", ".")
        git(root, "commit", "-qm", "fixture")
        return root

    return commit


@pytest.fixture
def copy_checkout(tmp_path, monkeypatch):
    # Copy .git as well. Tests can commit, add worktrees and alter index state.
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return lambda source: shutil.copytree(source, tmp_path / "checkout")


@pytest.fixture(scope="module")
def project_steps():
    return {1: "validate_setup"}


@pytest.fixture(scope="module")
def _project(tmp_path_factory, commit_fixture, project_steps):
    source = tmp_path_factory.mktemp("small-project")
    (source / "config").mkdir()
    (source / "scripts/build_harness").mkdir(parents=True)
    (source / "cumulusci.yml").write_text(
        """project:
  name: sandbox
  custom: {pricing: true, data: true, analytics: true, label: default}
orgs:
  scratch: {dev: {}}
flows:
  prepare_rlm_org:
    steps:
""" + "".join(f"      {number}: {{task: {name}}}\n" for number, name in project_steps.items())
    )
    (source / "config/flag_rules.yml").write_text(
        """version: 1
rules:
  - id: pricing-needs-data
    severity: error
    when: {pricing: true}
    needs: {data: true}
    fails_at: load
    basis: measured
    message: Pricing needs data.
"""
    )
    (source / "scripts/build_harness/scenarios.json").write_text(json.dumps({
        "scenarios": [{
            "scenario_id": "small", "org_shape": "dev", "days": 1,
            "org_alias_prefix": "x" * 80, "flag_overrides": {"analytics": False},
        }],
    }))
    (source / "scripts/build_harness/harness").mkdir(parents=True)
    (source / "scripts/build_harness/harness/step_control.py").write_text("# cooperative stop hook fixture\n")
    return commit_fixture(source)


@pytest.fixture
def checkout(_project, copy_checkout):
    return copy_checkout(_project)
