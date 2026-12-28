from pathlib import Path

import pytest
import yaml

from scripts.build_harness.parallel.adoption import check_scratch_steps


ROOT = Path(__file__).resolve().parents[3]


def test_actual_prepare_flow_has_scratch_auth_gates():
    cci = yaml.safe_load((ROOT / "cumulusci.yml").read_text())
    names = check_scratch_steps(cci, cci["project"]["custom"], "adoption-test", scratch=True)
    assert "fix_scratch_org_identity" in names
    assert "set_scratch_org_password" in names


def test_rejects_non_true_scratch():
    for value in (False, None, 1, "true"):
        with pytest.raises(ValueError, match="exactly True"):
            check_scratch_steps({}, {}, "x", scratch=value)


def test_rejects_missing_scratch_guard():
    cci = {"flows": {"prepare_rlm_org": {"steps": {1: {"task": "anything"}}}}}
    with pytest.raises(ValueError, match="No scratch guard"):
        check_scratch_steps(cci, {}, "x", scratch=True)


def test_requires_both_identity_and_password_gates():
    cci = {"flows": {"prepare_rlm_org": {"steps": {
        1: {"task": "fix_scratch_org_identity", "when": "org_config.scratch"},
        2: {"task": "set_scratch_org_password"},
    }}}}
    with pytest.raises(ValueError, match="set_scratch_org_password"):
        check_scratch_steps(cci, {}, "x", scratch=True)


def test_nested_scratch_guard_is_followed():
    cci = {"flows": {"prepare_rlm_org": {"steps": {1: {"flow": "prepare_core"}}},
                     "prepare_core": {"steps": {
                         1: {"task": "fix_scratch_org_identity", "when": "org_config.scratch"},
                         2: {"task": "set_scratch_org_password", "when": "org_config.scratch"},
                     }}}}
    assert check_scratch_steps(cci, {}, "x", scratch=True) == ["fix_scratch_org_identity", "set_scratch_org_password"]


def test_disabled_parent_flow_does_not_satisfy_required_gates():
    cci = {"flows": {
        "prepare_rlm_org": {"steps": {1: {"flow": "prepare_core", "when": "org_config.scratch and project_config.project__custom__enabled"}}},
        "prepare_core": {"steps": {
            1: {"task": "fix_scratch_org_identity", "when": "org_config.scratch"},
            2: {"task": "set_scratch_org_password", "when": "org_config.scratch"},
        }},
    }}
    with pytest.raises(ValueError, match="fix_scratch_org_identity.*set_scratch_org_password"):
        check_scratch_steps(cci, {"enabled": False}, "x", scratch=True)
