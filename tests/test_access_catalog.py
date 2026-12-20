"""tasks/access_catalog.py and the shipped catalog and baseline: the logic behind report_org_access."""
import json
import sys
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tasks import access_catalog as ac  # noqa: E402

FLAGS = {"tso": False, "clm": True, "personas": True}
ORG = {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"}


def flows():
    return {
        "root": {"steps": {
            1: {"task": "assign_permission_set_licenses", "options": {"api_names": ["CoreLic"]}},
            2: {"task": "assign_permission_set_licenses", "when": "project_config.project__custom__tso",
                "options": {"api_names": ["TemplateLic", "CoreLic"]}},
            3: {"flow": "child", "when": "project_config.project__custom__clm"},
            4: {"flow": "None"},
            5: {"task": "deploy", "options": {"api_names": ["NotAnAssignment"]}},
        }},
        "child": {"steps": {
            1: {"task": "assign_permission_set_groups_tolerant", "options": {"api_names": "GroupA, GroupB"}},
            2: {"task": "assign_permission_sets", "when": "project_config.project__custom__personas",
                "options": {"api_names": ["SetA"], "user_alias": "salesrep"}},
            3: {"task": "assign_permission_sets",
                "when": 'org_config.org_type != "Developer Edition" and project_config.project__custom__nope',
                "options": {"api_names": ["SetB"]}},
        }},
    }


def snapshot(**over):
    snap = {
        "available": {
            "license": {"CoreLic": {"total": 5, "used": 1}, "Extra": {"total": 1, "used": 0},
                        "Held": {"total": 1, "used": 1}, "Other": {"total": 1, "used": 0}},
            "permission_set": {"SetA": {"custom": True}, "SetB": {"custom": True}, "PlatformSet": {"custom": False}},
            "group": {"GroupA": {"namespace": None}, "PlatformGroup": {"namespace": "force"}},
        },
        "platform": {"license": ["CoreLic", "Extra", "Held", "Other"], "permission_set": ["PlatformSet"],
                     "group": ["PlatformGroup"]},
        "assigned": {ac.RUNNING_USER: {"license": ["CoreLic", "Held"], "permission_set": [], "group": ["GroupA"]},
                     "salesrep": {"license": [], "permission_set": [], "group": []}},
    }
    snap.update(over)
    return snap


CATALOG = {"version": 1,
           "when_available": [{"kind": "license", "reason": "template only", "names": ["TemplateLic"]},
                              {"kind": "group", "reason": "template only", "names": ["GroupB"]}],
           "implied": [{"kind": "license", "reason": "held", "names": ["Held"]}],
           "ignored": [{"kind": "license", "reason": "other cloud", "names": ["Other"]}]}


class EvaluateWhen(unittest.TestCase):
    def test_empty_runs(self):
        self.assertIs(ac.evaluate_when(None, {}, {}), True)
        self.assertIs(ac.evaluate_when("  ", {}, {}), True)

    def test_flags_and_org(self):
        e = "project_config.project__custom__a and (project_config.project__custom__b or not project_config.project__custom__c)"
        self.assertIs(ac.evaluate_when(e, {"a": True, "b": False, "c": False}, {}), True)
        self.assertIs(ac.evaluate_when(e, {"a": True, "b": False, "c": True}, {}), False)
        o = 'org_config.org_type != "Developer Edition"'
        self.assertIs(ac.evaluate_when(o, {}, {"org_type": "Enterprise Edition"}), True)
        self.assertIs(ac.evaluate_when(o, {}, {"org_type": "Developer Edition"}), False)

    def test_missing_flag_is_unknown_unless_it_cannot_matter(self):
        e = "project_config.project__custom__a and project_config.project__custom__gone"
        self.assertIs(ac.evaluate_when(e, {"a": True}, {}), ac.UNKNOWN)
        self.assertIs(ac.evaluate_when(e, {"a": False}, {}), False)
        self.assertIs(ac.evaluate_when("project_config.project__custom__a or project_config.project__custom__gone",
                                       {"a": True}, {}), True)
        self.assertIs(ac.evaluate_when("org_config.org_type == 'x'", {}, {}), ac.UNKNOWN)

    def test_outside_the_grammar_is_unknown_and_never_executed(self):
        for e in ("__import__('os').system('true')", "project_config.project__custom__a.__class__",
                  "1 +", "len('a')", "project_config.project__custom__a < 2"):
            self.assertIs(ac.evaluate_when(e, {"a": True}, {}), ac.UNKNOWN, e)


class CollectIntent(unittest.TestCase):
    def setUp(self):
        self.intent = {(e["kind"], e["name"], e["assignee"]): e for e in ac.collect_intent(flows(), "root", FLAGS, ORG)}

    def test_names_kinds_and_assignees(self):
        self.assertEqual(sorted(self.intent), sorted([
            ("license", "CoreLic", ac.RUNNING_USER), ("license", "TemplateLic", ac.RUNNING_USER),
            ("group", "GroupA", ac.RUNNING_USER), ("group", "GroupB", ac.RUNNING_USER),
            ("permission_set", "SetA", "salesrep"), ("permission_set", "SetB", ac.RUNNING_USER)]))

    def test_a_name_runs_if_any_of_its_steps_runs(self):
        self.assertIs(self.intent[("license", "CoreLic", ac.RUNNING_USER)]["runs"], True)
        self.assertEqual(self.intent[("license", "CoreLic", ac.RUNNING_USER)]["steps"], ["root/1", "root/2"])
        self.assertIs(self.intent[("license", "TemplateLic", ac.RUNNING_USER)]["runs"], False)

    def test_a_missing_flag_is_undetermined(self):
        self.assertIs(self.intent[("permission_set", "SetB", ac.RUNNING_USER)]["runs"], ac.UNKNOWN)

    def test_the_calling_step_condition_applies_to_the_called_flow(self):
        off = {(e["kind"], e["name"]): e["runs"]
               for e in ac.collect_intent(flows(), "root", {**FLAGS, "clm": False}, ORG)}
        self.assertIs(off[("group", "GroupA")], False)
        self.assertIs(off[("permission_set", "SetA")], False)

    def test_unknown_root_and_recursion_are_refused(self):
        with self.assertRaises(ac.CatalogError):
            ac.collect_intent(flows(), "nope", FLAGS, ORG)
        loop = {"a": {"steps": {1: {"flow": "b"}}}, "b": {"steps": {1: {"flow": "a"}}}}
        with self.assertRaises(ac.CatalogError):
            ac.collect_intent(loop, "a", {}, {})


class LoadCatalog(unittest.TestCase):
    def test_valid(self):
        cat = ac.load_catalog(CATALOG)
        self.assertEqual(cat["license"]["TemplateLic"]["tier"], "when_available")
        self.assertEqual(cat["license"]["Other"]["reason"], "other cloud")

    def test_refusals(self):
        bad = [
            None, {"version": 2}, {"version": 1, "surprise": []}, {"version": 1, "implied": {}},
            {"version": 1, "implied": [{"kind": "profile", "reason": "r", "names": ["A"]}]},
            {"version": 1, "implied": [{"kind": "license", "names": ["A"]}]},
            {"version": 1, "implied": [{"kind": "license", "reason": "r", "names": []}]},
            {"version": 1, "implied": [{"kind": "license", "reason": "r", "names": ["A"]}],
             "ignored": [{"kind": "license", "reason": "r", "names": ["A"]}]},
        ]
        for data in bad:
            with self.assertRaises(ac.CatalogError, msg=repr(data)):
                ac.load_catalog(data)


class BuildReport(unittest.TestCase):
    def report(self, flags=FLAGS, snap=None):
        return ac.build_report(ac.collect_intent(flows(), "root", flags, ORG), ac.load_catalog(CATALOG),
                               snap or snapshot())

    def states(self, report):
        return {(i["kind"], i["name"]): i["state"] for i in report["items"]}

    def test_states(self):
        s = self.states(self.report())
        self.assertEqual(s[("license", "CoreLic")], "assigned")
        self.assertEqual(s[("license", "TemplateLic")], "flag_off")
        self.assertEqual(s[("group", "GroupA")], "assigned")
        self.assertEqual(s[("group", "GroupB")], "skipped_absent")
        self.assertEqual(s[("permission_set", "SetA")], "not_assigned")
        self.assertEqual(s[("permission_set", "SetB")], "undetermined")

    def test_a_running_required_name_the_org_lacks_is_missing_and_a_when_available_one_is_skipped(self):
        snap = snapshot()
        del snap["available"]["license"]["CoreLic"]
        s = self.states(self.report({**FLAGS, "tso": True}, snap))
        self.assertEqual(s[("license", "CoreLic")], "missing")
        self.assertEqual(s[("license", "TemplateLic")], "skipped_absent")

    def test_no_seat_and_no_such_user(self):
        snap = snapshot()
        snap["available"]["license"]["CoreLic"] = {"total": 1, "used": 1}
        snap["assigned"][ac.RUNNING_USER]["license"] = []
        del snap["assigned"]["salesrep"]
        s = self.states(self.report(snap=snap))
        self.assertEqual(s[("license", "CoreLic")], "no_seat")
        self.assertEqual(s[("permission_set", "SetA")], "no_such_user")

    def test_unnamed_available_leaves_out_named_implied_and_ignored(self):
        r = self.report()
        self.assertEqual(r["unnamed_available"], {"license": ["Extra"], "permission_set": ["PlatformSet"],
                                                  "group": ["PlatformGroup"]})

    def test_attention_is_only_running_steps_whose_name_is_not_held(self):
        self.assertEqual([(i["name"], i["state"]) for i in ac.attention(self.report())], [("SetA", "not_assigned")])

    def test_a_when_available_name_no_step_assigns_is_reported(self):
        cat = ac.load_catalog({"version": 1, "when_available": [{"kind": "license", "reason": "r", "names": ["Typo"]}]})
        r = ac.build_report(ac.collect_intent(flows(), "root", FLAGS, ORG), cat, snapshot())
        self.assertEqual(r["catalog_names_no_step_assigns"], ["license:Typo"])


class Baseline(unittest.TestCase):
    def setUp(self):
        self.report = BuildReport().report()
        self.baseline = ac.to_baseline(self.report, "ent")

    def test_an_org_matches_its_own_baseline(self):
        self.assertFalse(ac.differs(ac.compare_baseline(self.report, self.baseline)))

    def test_additions_and_removals_are_named(self):
        snap = snapshot()
        snap["platform"]["license"] = ["CoreLic", "Held", "Other", "NewInRelease"]
        snap["available"]["group"]["GroupB"] = {"namespace": "force"}
        snap["assigned"][ac.RUNNING_USER]["group"].append("GroupB")
        diff = ac.compare_baseline(BuildReport().report(snap=snap), self.baseline)
        self.assertEqual(diff["new_unnamed"], ["license:NewInRelease"])
        self.assertEqual(diff["no_longer_unnamed"], ["license:Extra"])
        self.assertEqual(diff["no_longer_skipped"], ["group:GroupB"])
        self.assertTrue(ac.differs(diff))

    def test_malformed_baselines_are_refused(self):
        for bad in (None, {"version": 2}, {"version": 1}, {"version": 1, "unnamed_available": {"license": []}},
                    {"version": 1, "unnamed_available": {k: [] for k in ac.KINDS}}):
            with self.assertRaises(ac.CatalogError, msg=repr(bad)):
                ac.compare_baseline(self.report, bad)


class ShippedFiles(unittest.TestCase):
    """The catalog and baseline in the repository agree with cumulusci.yml."""

    @classmethod
    def setUpClass(cls):
        cls.cci = yaml.safe_load((REPO / "cumulusci.yml").read_text())
        cls.catalog = ac.load_catalog(yaml.safe_load((REPO / "config" / "access_catalog.yml").read_text()))
        cls.flags = cls.cci["project"]["custom"]
        cls.intent = ac.collect_intent(cls.cci["flows"], "prepare_rlm_org", cls.flags,
                                       {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"})

    def test_every_assignment_step_condition_can_be_evaluated(self):
        self.assertEqual([e["name"] for e in self.intent if e["runs"] is ac.UNKNOWN], [])

    def test_every_when_available_name_is_assigned_by_some_step(self):
        named = {(e["kind"], e["name"]) for e in self.intent}
        stale = [(k, n) for k in ac.KINDS for n, m in self.catalog[k].items()
                 if m["tier"] == "when_available" and (k, n) not in named]
        self.assertEqual(stale, [])

    def test_no_step_assigns_a_name_the_catalog_calls_implied_or_ignored(self):
        clash = [(e["kind"], e["name"]) for e in self.intent
                 if self.catalog[e["kind"]].get(e["name"], {}).get("tier") in ("implied", "ignored")]
        self.assertEqual(clash, [])

    def test_the_assignment_tasks_are_the_ones_the_flows_use(self):
        used = {s.get("task") for f in self.cci["flows"].values() for s in (f.get("steps") or {}).values()
                if isinstance(s, dict) and "assign_permission" in str(s.get("task"))}
        self.assertEqual(used - set(ac.ASSIGN_TASKS), set())

    def test_the_ent_baseline_is_well_formed_and_names_nothing_a_step_or_the_catalog_covers(self):
        baseline = json.loads((REPO / "config" / "access_baselines" / "ent.json").read_text())
        self.assertEqual(baseline["version"], 1)
        named = {(e["kind"], e["name"]) for e in self.intent}
        for kind in ac.KINDS:
            names = baseline["unnamed_available"][kind]
            self.assertEqual(names, sorted(names))
            for name in names:
                self.assertNotIn((kind, name), named)
                self.assertNotIn(self.catalog[kind].get(name, {}).get("tier"), ("implied", "ignored"), name)


if __name__ == "__main__":
    unittest.main()
