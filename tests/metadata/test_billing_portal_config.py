"""Offline regression coverage for Billing Portal flow gating."""

import re
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent.parent.parent
FLAG_PATTERN = re.compile(
    r"project_config\.project__custom__([A-Za-z_][A-Za-z0-9_]*)"
)


def _flags(condition):
    return set(FLAG_PATTERN.findall(condition))


def test_every_billing_portal_task_requires_billing_and_portal_flags():
    data = yaml.safe_load((ROOT / "cumulusci.yml").read_text(encoding="utf-8"))
    steps = data["flows"]["prepare_billing_portal"]["steps"]

    # Steps 2 and 4 patched and reverted a tracked file; the deploy task now substitutes in its package.
    assert sorted(steps) == [1, 3, 5, 6, 7, 8]
    for step_number, step in steps.items():
        flags = _flags(step.get("when", ""))
        assert "billing" in flags, step_number
        assert "billing_portal" in flags, step_number


def test_only_bundle_deploy_steps_require_billing_portal_deploy():
    data = yaml.safe_load((ROOT / "cumulusci.yml").read_text(encoding="utf-8"))
    steps = data["flows"]["prepare_billing_portal"]["steps"]

    for step_number in (3, 6, 7, 8):
        assert "billing_portal_deploy" in _flags(steps[step_number]["when"])
    for step_number in (1, 5):
        assert "billing_portal_deploy" not in _flags(steps[step_number]["when"])


def test_sample_portal_user_steps_follow_the_seed_that_creates_its_account():
    """Steps 6-8 use the account seed_billing_arrangement_sample creates (todo 256): they carry
    its gate, and prepare_billing runs prepare_billing_portal after that seed."""
    data = yaml.safe_load((ROOT / "cumulusci.yml").read_text(encoding="utf-8"))
    portal = data["flows"]["prepare_billing_portal"]["steps"]
    billing = data["flows"]["prepare_billing"]["steps"]

    seed_step = next(n for n, s in billing.items() if s.get("task") == "seed_billing_arrangement_sample")
    portal_step = next(n for n, s in billing.items() if s.get("flow") == "prepare_billing_portal")
    assert portal_step > seed_step

    seed_condition = billing[seed_step]["when"]
    for step_number in (6, 7, 8):
        condition = portal[step_number]["when"]
        assert _flags(seed_condition) <= _flags(condition), step_number
        assert "not project_config.project__custom__refresh" in condition, step_number
    assert portal[6]["task"] == "create_billing_portal_sample_user"
    assert portal[7]["options"]["user_alias"] == portal[8]["options"]["user_alias"] == "billport"


if __name__ == "__main__":
    # A pytest-style suite: run directly, it would otherwise exit 0 having collected nothing.
    # Hand the file to pytest so `python tests/metadata/test_billing_portal_config.py` runs it like the gate does.
    import pytest
    import sys
    sys.exit(pytest.main(["-q", __file__]))
