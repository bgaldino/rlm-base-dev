#!/usr/bin/env python3
"""Mechanism tests for tests/_harness.py, the shared check() aggregator.

Each case writes a small suite to a temp directory, runs it in a subprocess with this directory
on its path, and checks the exit status and the outcome line. Every case is a way a hand-rolled
copy once reported a broken run as a pass. Run directly: `python tests/test_harness.py`.
"""
import ast
import os
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from _harness import Harness  # noqa: E402

harness = Harness("shared harness mechanism", expected=45)
check = harness.check


def run_suite(body):
    """Run `body` as a suite that imports _harness; return (exit status, combined output)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "suite.py")
        with open(path, "w") as fh:
            fh.write("import os, sys\nsys.path.insert(0, %r)\nfrom _harness import Harness\n" % HERE)
            fh.write(textwrap.dedent(body))
        proc = subprocess.run([sys.executable, path], capture_output=True, text=True, timeout=60)
        return proc.returncode, proc.stdout + proc.stderr


def expect(label, body, status, *needles):
    code, out = run_suite(body)
    check(f"{label}: exits {status}", code == status, f"exit {code}; output:\n{out}")
    for needle in needles:
        check(f"{label}: says {needle!r}", needle in out, out)


def test_passing_and_failing_runs():
    expect("all pass", """
        h = Harness("demo")
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 0, "2/2 checks passed.")
    expect("one failure", """
        h = Harness("demo")
        def test_a(): h.check("one", True); h.check("two", False, "why")
        sys.exit(h.run_groups(globals()))
    """, 1, "1 FAILED: two", "[FAIL] two — why")


def test_raising_groups_are_results():
    expect("a group raises", """
        h = Harness("demo")
        def test_a(): h.check("before", True); raise ValueError("boom")
        def test_b(): h.check("later group still ran", True)
        sys.exit(h.run_groups(globals()))
    """, 1, "test_a ran without raising", "later group still ran", "ValueError: boom")
    expect("a group calls sys.exit(0)", """
        h = Harness("demo")
        def test_a(): h.check("before", True); sys.exit(0)
        sys.exit(h.run_groups(globals()))
    """, 1, "test_a ran without raising", "SystemExit")


def test_runs_that_never_finish_are_aborted():
    expect("a driver raises before finish", """
        h = Harness("demo")
        h.check("one", True)
        raise RuntimeError("driver broke")
    """, 1, "ABORTED", "1 check(s) registered")
    expect("an early sys.exit(0)", """
        h = Harness("demo")
        h.check("one", True)
        sys.exit(0)
    """, 1, "ABORTED")
    expect("a bare finish() on a failing run", """
        h = Harness("demo")
        h.check("one", False)
        h.finish()
    """, 1, "1 FAILED: one")
    expect("a sys.exit(0) before any check", """
        h = Harness("demo")
        sys.exit(0)
    """, 1, "ABORTED", "0 check(s) registered")
    expect("a __main__ guard that never runs", """
        h = Harness("demo")
        def test_a(): h.check("one", True)
        if __name__ == "main":
            sys.exit(h.run_groups(globals()))
    """, 1, "ABORTED")
    expect("manual finish passes", """
        h = Harness("demo")
        h.check("one", True)
        sys.exit(h.finish())
    """, 0, "1/1 checks passed.")


def test_checks_after_the_summary_void_it():
    expect("a passing check after finish", """
        h = Harness("demo")
        h.check("one", True)
        code = h.finish()
        h.check("late", True)
        sys.exit(code)
    """, 1, "CHECKS AFTER THE SUMMARY: 1", "VOID")
    expect("a failing check after finish", """
        h = Harness("demo")
        h.check("one", True)
        code = h.finish()
        h.check("late", False)
        sys.exit(code)
    """, 1, "1 of them failed: late")


def test_empty_and_miscounted_runs():
    expect("zero checks", """
        h = Harness("demo")
        sys.exit(h.run_groups(globals()))
    """, 1, "NO CHECKS RAN")
    expect("expected count too high", """
        h = Harness("demo", expected=3)
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 1, "CHECK COUNT: 2 registered, expected exactly 3")
    expect("expected count too low", """
        h = Harness("demo", expected=1)
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 1, "CHECK COUNT: 2 registered, expected exactly 1")
    expect("a loop whose data went empty", """
        h = Harness("demo", expected=3)
        CASES = []
        def test_a():
            h.check("fixed", True)
            for case in CASES:
                h.check(case, True)
        sys.exit(h.run_groups(globals()))
    """, 1, "CHECK COUNT: 1 registered")
    expect("exact expected count passes", """
        h = Harness("demo", expected=2)
        def test_a(): h.check("one", True); h.check("two", True)
        sys.exit(h.run_groups(globals()))
    """, 0, "2/2 checks passed.")


def test_output_errors_cannot_turn_a_failure_into_a_pass():
    expect("a raising flush in the summary of a failing run", """
        class Broken:
            def __init__(self, real): self.real = real
            def write(self, s): return self.real.write(s)
            def flush(self): raise OSError("flush failed")
        h = Harness("demo")
        h.check("one", False)
        sys.stdout = Broken(sys.__stdout__)
        code = h.finish()
        sys.stdout = sys.__stdout__
        sys.exit(code)
    """, 1)
    expect("a raising flush in the exit hook", """
        class Broken:
            def __init__(self, real): self.real = real
            def write(self, s): return self.real.write(s)
            def flush(self): raise OSError("flush failed")
        h = Harness("demo")
        h.check("one", True)
        sys.stdout = Broken(sys.__stdout__)
        sys.exit(0)
    """, 1)


# --- New suites use the shared harness (todo 568) -------------------------------------------------
# Every top-level suite either imports `_harness` or is pytest-style and hands itself to
# `pytest.main` in its `__main__`. A suite that does neither keeps its own accounting, which is how
# the hand-rolled copies drifted. LEGACY_SUITES are the ones that predate this rule. The list only
# shrinks: a new suite outside both models fails here, and so does a listed suite that has migrated
# (remove it from the list).
LEGACY_SUITES = frozenset((
    "test_add_product_sentences.py",
    "test_agent_launch_checks.py",
    "test_agents_common.py",
    "test_analytics_setup_helper.py",
    "test_audit_data_plans.py",
    "test_billing_flow_copies.py",
    "test_branch_scope.py",
    "test_bsg_modal_dates_source.py",
    "test_build_billing_ui_module.py",
    "test_build_quote_ramp_args.py",
    "test_bump_api_version.py",
    "test_cci_task_option_values.py",
    "test_cci_task_org_option.py",
    "test_check_classification_attrs.py",
    "test_check_node_ca.py",
    "test_check_permission_set_dependencies.py",
    "test_check_plan_readme_consistency.py",
    "test_check_plan_readme_discovery.py",
    "test_check_private_refs.py",
    "test_check_release_refs.py",
    "test_check_sfdmu_layering.py",
    "test_check_skill_staleness.py",
    "test_claude_hooks.py",
    "test_clm_clause_sets.py",
    "test_cml_tool.py",
    "test_collection_plan_page_fields.py",
    "test_collections_dashboard_access.py",
    "test_commit_signatures.py",
    "test_configure_revenue_settings_guard.py",
    "test_context_service_node_mapping_merge.py",
    "test_decision_table_tasks.py",
    "test_decision_tables_client.py",
    "test_decision_tables_toolkit.py",
    "test_df_workshop_replay.py",
    "test_doc_build_steps.py",
    "test_doc_snapshot_presets.py",
    "test_docker_publish.py",
    "test_dockerignore.py",
    "test_empty_recycle_bin.py",
    "test_enable_dro_fallout_jeopardy.py",
    "test_erd_doc_counts.py",
    "test_erd_field_gate.py",
    "test_erd_validator_describe.py",
    "test_expression_sets_toolkit.py",
    "test_extend_stdctx.py",
    "test_fulfillment_scope_tolerance.py",
    "test_generate_cci_reference.py",
    "test_generate_plan_readme.py",
    "test_implementation_planning_ledger.py",
    "test_mcp_scripts_security.py",
    "test_node_line.py",
    "test_org_cleanup.py",
    "test_post_process_extraction.py",
    "test_pr_gate.py",
    "test_procedure_plan_overlay_activation.py",
    "test_project_api_version.py",
    "test_project_memory_schema.py",
    "test_qb_multicurrency_data.py",
    "test_record_action_helper.py",
    "test_renewal_bucket_planner.py",
    "test_repair_pricing_schedules_toggle.py",
    "test_repo_paths.py",
    "test_rlm_apex_file.py",
    "test_rlm_community.py",
    "test_rlm_configure_search_index.py",
    "test_rlm_enable_change_data_capture.py",
    "test_rlm_mcp_configure.py",
    "test_rlm_stamp_commit.py",
    "test_robot_salesforce_api_auth.py",
    "test_robot_session_url_logging.py",
    "test_run_as_probe.py",
    "test_search_index_readiness.py",
    "test_sf_cli.py",
    "test_sf_token.py",
    "test_sfdmu_conditional_steps.py",
    "test_sfdmu_csv_expectation.py",
    "test_sfdmu_export.py",
    "test_sfdmu_id_lookup_wiring.py",
    "test_sfdmu_id_lookups.py",
    "test_sfdmu_product_view.py",
    "test_skill_manifest_audit.py",
    "test_snapshot_attribution.py",
    "test_snapshot_dev_guide.py",
    "test_snapshot_guard.py",
    "test_snapshot_help.py",
    "test_snapshot_site_guide.py",
    "test_toolchain_audit.py",
    "test_ui_check.py",
    "test_update_toolchain_sf.py",
    "test_validate_keys_targets.py",
    "test_validate_setup_chrome.py",
    "test_validate_setup_sf.py",
    "test_verify_backdated_billing.py",
    "test_wait_for_org_readiness.py",
    "test_workflow_policy.py",
))


def suite_model(path):
    """'harness', 'pytest' or 'other' for a top-level suite, read from its AST."""
    tree = ast.parse(open(path).read())
    if any(isinstance(n, ast.ImportFrom) and n.module == "_harness" for n in ast.walk(tree)):
        return "harness"
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "main"
           and isinstance(n.func.value, ast.Name) and n.func.value.id == "pytest"
           for n in ast.walk(tree)):
        return "pytest"
    return "other"


def test_new_suites_use_the_shared_harness():
    suites = sorted(n for n in os.listdir(HERE) if n.startswith("test_") and n.endswith(".py"))
    models = {n: suite_model(os.path.join(HERE, n)) for n in suites}
    new_other = [n for n in suites if models[n] == "other" and n not in LEGACY_SUITES]
    check("every top-level suite outside LEGACY_SUITES imports tests/_harness.py or is pytest-style "
          "(a __main__ that calls pytest.main); give a new suite `from _harness import Harness`",
          not new_other, ", ".join(new_other))
    stale = sorted(n for n in LEGACY_SUITES if models.get(n) != "other")
    check("every LEGACY_SUITES entry still exists and still keeps its own accounting; remove the "
          "ones that migrated or were deleted, so the list only shrinks",
          not stale, ", ".join(stale))


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
