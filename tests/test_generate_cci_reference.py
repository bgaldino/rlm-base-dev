"""Regression tests for the generated CCI reference helpers."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.ai.generate_cci_reference import _scan_when_clauses, with_contents  # noqa: E402


def test_scan_when_clauses_matches_complete_feature_flag_names():
    data = {
        "project": {
            "custom": {
                "billing": True,
                "billing_portal": True,
                "billing_portal_deploy": True,
                "billing_ui": True,
            }
        },
        "flows": {
            "prepare_billing": {
                "steps": {
                    1: {
                        "task": "deploy_billing",
                        "when": "project_config.project__custom__billing",
                    },
                    2: {
                        "task": "deploy_billing_ui",
                        "when": (
                            "project_config.project__custom__billing and "
                            "project_config.project__custom__billing_ui"
                        ),
                    },
                }
            },
            "prepare_billing_portal": {
                "steps": {
                    1: {
                        "task": "create_billing_portal",
                        "when": "project_config.project__custom__billing_portal",
                    },
                    2: {
                        "task": "deploy_billing_portal",
                        "when": (
                            "project_config.project__custom__billing_portal and "
                            "project_config.project__custom__billing_portal_deploy"
                        ),
                    },
                }
            },
        },
    }

    usage = _scan_when_clauses(data)

    assert usage["billing"] == [
        "`prepare_billing` step 1 → `deploy_billing`",
        "`prepare_billing` step 2 → `deploy_billing_ui`",
    ]
    assert usage["billing_ui"] == [
        "`prepare_billing` step 2 → `deploy_billing_ui`"
    ]
    assert usage["billing_portal"] == [
        "`prepare_billing_portal` step 1 → `create_billing_portal`",
        "`prepare_billing_portal` step 2 → `deploy_billing_portal`",
    ]
    assert usage["billing_portal_deploy"] == [
        "`prepare_billing_portal` step 2 → `deploy_billing_portal`"
    ]


def test_scan_when_clauses_does_not_treat_a_longer_flag_as_a_prefix_match():
    data = {
        "project": {
            "custom": {
                "billing_portal": True,
                "billing_portal_deploy": True,
            }
        },
        "flows": {
            "synthetic": {
                "steps": {
                    1: {
                        "task": "deploy",
                        "when": "project_config.project__custom__billing_portal_deploy",
                    }
                }
            }
        },
    }

    usage = _scan_when_clauses(data)

    assert "billing_portal" not in usage
    assert usage["billing_portal_deploy"] == ["`synthetic` step 1 → `deploy`"]


def test_scan_when_clauses_reads_a_flow_step_tasks_own_gates():
    # todo 526: extend_context_definitions_concurrent carries the gates of the creates it runs.
    data = {
        "project": {"custom": {"billing": True, "rating": True}},
        "tasks": {
            "coordinator": {
                "options": {
                    "steps": [
                        {"task": "always"},
                        {"task": "bill", "when": "project_config.project__custom__billing"},
                    ]
                }
            }
        },
        "flows": {"synthetic": {"steps": {1: {"task": "coordinator"}}}},
    }

    usage = _scan_when_clauses(data)

    assert usage == {"billing": ["`synthetic` step 1 → `coordinator` → `bill`"]}


def test_long_page_gets_a_contents_list_and_a_short_one_does_not():
    page = "# T\n\n## Data Management - Extract\n\nx\n\n## YAML Anchors (lists/maps)\n\ny"
    assert with_contents(page) == page
    assert with_contents(page, over=5) == page.replace(
        "## Data", "## Contents\n\n- [Data Management - Extract](#data-management---extract)\n"
        "- [YAML Anchors (lists/maps)](#yaml-anchors-listsmaps)\n\n## Data", 1)


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

if __name__ == "__main__":
    sys.exit(Harness("generate cci reference").run_tests(globals()))
