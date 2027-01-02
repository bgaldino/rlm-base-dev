#!/usr/bin/env python3
"""Where the enable_revenue_insights step runs: every build, not a template source build (tso). Also that
validate_setup requires Playwright, and that a build does not while Document Builder has a Robot fallback.

    python tests/cci_tasks/test_enable_revenue_insights.py

Offline, against the repository's own cumulusci.yml. What the step does in a browser is covered in
tests/setup_ui/test_setup_ui.py and tests/setup_ui/test_setup_ui_browser.py.
"""
import re
import types
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent.parent
TASK = "enable_revenue_insights"
TSO = "project_config.project__custom__tso"

try:
    from jinja2.sandbox import ImmutableSandboxedEnvironment
    _JINJA = ImmutableSandboxedEnvironment()
except ImportError:  # jinja2 ships with CumulusCI; absent in the bare offline environment
    _JINJA = None


def evaluate(expression, tso):
    """``expression`` as CumulusCI evaluates a ``when:``, with only the tso flag set."""
    project_config = types.SimpleNamespace(project__custom__tso=tso)
    if _JINJA is not None:
        return bool(_JINJA.compile_expression(expression)(project_config=project_config))
    return bool(eval(expression, {"__builtins__": {}}, {"project_config": project_config}))  # noqa: S307


class FlowWiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))

    def reached(self, flow, seen=None):
        """Every task and flow under ``flow``, through its sub-flows, with every ``when:`` ignored."""
        seen = set() if seen is None else seen
        for step in self.cfg["flows"].get(flow, {}).get("steps", {}).values():
            for name in (step.get("task"), step.get("flow")):
                if name and name not in seen:
                    seen.add(name)
                    if name == step.get("flow"):
                        self.reached(name, seen)
        return seen

    def steps_naming(self, name):
        return [(flow, number) for flow, body in self.cfg["flows"].items()
                for number, step in body.get("steps", {}).items() if step.get("task") == name]

    def test_one_step_runs_it_after_the_revenue_settings_steps(self):
        self.assertEqual(self.steps_naming(TASK), [("prepare_revenue_settings", 4)])
        steps = self.cfg["flows"]["prepare_revenue_settings"]["steps"]
        self.assertEqual(max(steps), 4)
        self.assertEqual([steps[1]["task"], steps[2]["task"]], ["configure_revenue_settings"] * 2)

    def test_the_tso_flag_skips_it(self):
        when = self.cfg["flows"]["prepare_revenue_settings"]["steps"][4]["when"]
        self.assertEqual(when, f"not {TSO}")
        self.assertTrue(evaluate(when, tso=False))
        self.assertFalse(evaluate(when, tso=True))

    def test_the_build_reaches_it_through_prepare_revenue_settings(self):
        build = self.cfg["flows"]["prepare_rlm_org"]["steps"]
        self.assertIn("prepare_revenue_settings", [s.get("flow") for s in build.values()])
        # CCI ignores a when: on a flow: step, so the guard must be on the task step, and the flow step unguarded
        self.assertFalse([s for s in build.values() if s.get("flow") == "prepare_revenue_settings" and "when" in s])
        self.assertIn(TASK, self.reached("prepare_rlm_org"))

    def test_promotions_and_template_flows_do_not_run_it(self):
        for flow in ("prepare_promotions", "prepare_promotions_default", "prepare_tso", "prepare_snapshot_org"):
            self.assertNotIn(TASK, self.reached(flow), flow)

    def test_task_definition(self):
        task = self.cfg["tasks"][TASK]
        self.assertEqual(task["class_path"], "tasks.rlm_enable_revenue_insights.EnableRevenueInsights")
        self.assertEqual(task["group"], self.cfg["tasks"]["enable_document_builder_toggle"]["group"])
        for words in ("Skipped", "Quote.IsRevenueRecommendationEnabled", "prepare_promotions", "tso",
                      "validate_setup -o auto_fix_ui true"):
            self.assertIn(words, " ".join(task["description"].split()), words)

    def test_setup_requires_playwright_and_a_build_does_not_while_the_robot_fallback_is_there(self):
        # The harness preflight is in tests/setup_ui/test_setup_ui.py. When the Document Builder task loses its Robot
        # suite, both calls lose the option and both tests go.
        # Neither downloads anything unasked: auto_fix_ui is off in the task, and the flow step does not turn it on.
        options = self.cfg["tasks"]["validate_setup"]["options"]
        self.assertIs(options["require_ui"], True)
        self.assertIs(options["auto_fix_ui"], False)
        self.assertIs(options["fail_on_error"], True)  # without it, a failed check does not fail the task
        wrapper = (REPO / "tasks/rlm_enable_document_builder_toggle.py").read_text(encoding="utf-8")
        suite = re.search(r'^ROBOT_SUITE = "(.+)"$', wrapper, re.M)
        self.assertTrue(suite and (REPO / suite[1]).is_file(), "no Robot fallback: a build can require Playwright now")
        steps = {number: step.get("options") for number, step in self.cfg["flows"]["prepare_core"]["steps"].items()
                 if step.get("task") == "validate_setup"}
        self.assertEqual(steps, {3: {"require_ui": False}})


if __name__ == "__main__":
    unittest.main()
