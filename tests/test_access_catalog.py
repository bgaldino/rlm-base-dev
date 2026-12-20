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
            6: {"task": "assign_persona_group"},
            7: {"task": "renamed_but_not_an_assignment", "options": {"api_names": ["AlsoNot"]}},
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


TASKS = {
    "assign_persona_group": {"class_path": "tasks.x.AssignPermissionSetGroupsTolerant",
                             "options": {"api_names": ["PersonaGroup"], "user_alias": "salesrep"}},
    "renamed_but_not_an_assignment": {"class_path": "tasks.x.SomethingElse"},
}


def intent_of(flags=FLAGS):
    return ac.collect_intent(flows(), "root", flags, ORG, TASKS)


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

    def test_a_flag_is_compared_by_its_value(self):
        e = 'project_config.project__custom__edition == "x"'
        self.assertIs(ac.evaluate_when(e, {"edition": "x"}, {}), True)
        self.assertIs(ac.evaluate_when(e, {"edition": "y"}, {}), False)
        self.assertIs(ac.evaluate_when("project_config.project__custom__edition", {"edition": ""}, {}), False)

    def test_outside_the_grammar_is_unknown_and_never_executed(self):
        for e in ("__import__('os').system('true')", "project_config.project__custom__a.__class__",
                  "1 +", "len('a')", "project_config.project__custom__a < 2",
                  "project_config.project__custom__a and __flag_a"):
            self.assertIs(ac.evaluate_when(e, {"a": True}, {}), ac.UNKNOWN, e)


class CollectIntent(unittest.TestCase):
    def setUp(self):
        self.intent = {(e["kind"], e["name"], e["assignee"]): e for e in intent_of()}

    def test_names_kinds_and_assignees(self):
        self.assertEqual(sorted(self.intent), sorted([
            ("license", "CoreLic", ac.RUNNING_USER), ("license", "TemplateLic", ac.RUNNING_USER),
            ("group", "GroupA", ac.RUNNING_USER), ("group", "GroupB", ac.RUNNING_USER),
            ("permission_set", "SetA", "salesrep"), ("permission_set", "SetB", ac.RUNNING_USER),
            ("group", "PersonaGroup", "salesrep")]))

    def test_a_task_registered_on_an_assignment_class_counts_with_its_own_options(self):
        self.assertIs(self.intent[("group", "PersonaGroup", "salesrep")]["runs"], True)
        without = ac.collect_intent(flows(), "root", FLAGS, ORG)
        self.assertNotIn("PersonaGroup", [e["name"] for e in without])

    def test_step_options_win_over_the_task_definition_and_odd_definitions_are_tolerated(self):
        f = {"r": {"steps": {1: {"task": "t", "options": {"user_alias": "billport"}},
                             2: {"task": "assign_permission_sets", "options": {"api_names": ["A"]}},
                             3: {"task": None}}}}
        tasks = {"t": TASKS["assign_persona_group"], "assign_permission_sets": "x"}
        got = {(e["name"], e["assignee"]) for e in ac.collect_intent(f, "r", {}, {}, tasks)}
        self.assertEqual(got, {("PersonaGroup", "billport"), ("A", ac.RUNNING_USER)})

    def test_a_flow_called_twice_lists_each_step_once(self):
        f = {"r": {"steps": {1: {"flow": "c"}, 2: {"flow": "c"}}},
             "c": {"steps": {1: {"task": "assign_permission_sets", "options": {"api_names": ["A"]}}}}}
        self.assertEqual(ac.collect_intent(f, "r", {}, {})[0]["steps"], ["c/1"])

    def test_api_names_that_are_not_names_are_refused(self):
        bad = {"root": {"steps": {1: {"task": "assign_permission_sets", "options": {"api_names": ["A", 7]}}}}}
        with self.assertRaises(ac.CatalogError):
            ac.collect_intent(bad, "root", {}, {})

    def test_a_name_runs_if_any_of_its_steps_runs(self):
        self.assertIs(self.intent[("license", "CoreLic", ac.RUNNING_USER)]["runs"], True)
        self.assertEqual(self.intent[("license", "CoreLic", ac.RUNNING_USER)]["steps"], ["root/1", "root/2"])
        self.assertIs(self.intent[("license", "TemplateLic", ac.RUNNING_USER)]["runs"], False)

    def test_a_missing_flag_is_undetermined(self):
        self.assertIs(self.intent[("permission_set", "SetB", ac.RUNNING_USER)]["runs"], ac.UNKNOWN)

    def test_a_condition_on_a_step_that_calls_a_flow_is_ignored_as_cumulusci_ignores_it(self):
        off = {(e["kind"], e["name"]): e["runs"]
               for e in intent_of({**FLAGS, "clm": False})}
        self.assertIs(off[("group", "GroupA")], True)
        self.assertIs(off[("permission_set", "SetA")], True)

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
        return ac.build_report(intent_of(flags), ac.load_catalog(CATALOG),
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
        self.assertEqual(s[("group", "PersonaGroup")], "missing")

    def test_a_running_required_name_the_org_lacks_is_missing_and_a_when_available_one_is_skipped(self):
        snap = snapshot()
        del snap["available"]["license"]["CoreLic"]
        s = self.states(self.report({**FLAGS, "tso": True}, snap))
        self.assertEqual(s[("license", "CoreLic")], "missing")
        self.assertEqual(s[("license", "TemplateLic")], "skipped_absent")

    def test_a_packaged_item_does_not_pass_for_the_local_one_of_the_same_name(self):
        snap = snapshot()
        snap["available"]["permission_set"]["pkg__SetA"] = {"name": "SetA", "namespace": "pkg", "custom": True}
        snap["assigned"]["salesrep"]["permission_set"] = ["pkg__SetA"]
        self.assertEqual(self.states(self.report(snap=snap))[("permission_set", "SetA")], "not_assigned")

    def test_a_name_the_org_has_only_under_a_namespace_resolves_to_it(self):
        snap = snapshot()
        del snap["available"]["permission_set"]["SetA"]
        snap["available"]["permission_set"]["pkg__SetA"] = {"name": "SetA", "namespace": "pkg", "custom": False}
        snap["platform"]["permission_set"].append("pkg__SetA")
        snap["assigned"]["salesrep"]["permission_set"] = ["pkg__SetA"]
        report = self.report(snap=snap)
        self.assertEqual(self.states(report)[("permission_set", "SetA")], "assigned")
        self.assertNotIn("pkg__SetA", report["unnamed_available"]["permission_set"])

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
        self.assertEqual(sorted((i["name"], i["state"]) for i in ac.attention(self.report())),
                         [("PersonaGroup", "missing"), ("SetA", "not_assigned")])

    def test_a_when_available_name_no_step_assigns_is_reported(self):
        cat = ac.load_catalog({"version": 1, "when_available": [{"kind": "license", "reason": "r", "names": ["Typo"]}]})
        r = ac.build_report(intent_of(), cat, snapshot())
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
                                       {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"},
                                       cls.cci["tasks"])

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

    def test_every_task_on_an_assignment_class_is_recognised(self):
        """A project task whose class name says it assigns must map to a kind, whatever it is called."""
        for name, definition in self.cci["tasks"].items():
            cls_name = str((definition or {}).get("class_path") or "").rsplit(".", 1)[-1]
            if "AssignPermissionSet" in cls_name:
                self.assertIn(cls_name, ac.ASSIGN_CLASSES, name)
        named = {(e["kind"], e["name"], e["assignee"]) for e in self.intent}
        self.assertIn(("group", "RLM_Sales_Representative", "salesrep"), named)

    def test_no_flow_step_uses_an_assignment_looking_task_the_walker_does_not_know(self):
        used = {s.get("task") for f in self.cci["flows"].values() for s in (f.get("steps") or {}).values()
                if isinstance(s, dict) and "assign_perm" in str(s.get("task"))}
        unknown = {t for t in used if ac._task_kind(t, self.cci["tasks"]) is None}
        self.assertEqual(unknown, set())

    def test_the_ent_baseline_is_well_formed_and_names_nothing_a_step_or_the_catalog_covers(self):
        baseline = json.loads((REPO / "config" / "access_baselines" / "ent.json").read_text())
        self.assertEqual(baseline["version"], 1)
        named = {(e["kind"], e["name"]) for e in self.intent}
        for kind in ac.KINDS:
            names = baseline["unnamed_available"][kind]
            self.assertEqual(names, sorted(names))
            # An entry is as the org spells it. A namespaced one (ns__Name) is compared as written:
            # whether a bare name stands for it depends on the org having no bare item of that name,
            # which only the live run that regenerates the baseline can tell.
            for name in names:
                self.assertNotIn((kind, name), named)
                self.assertNotIn(self.catalog[kind].get(name, {}).get("tier"), ("implied", "ignored"), name)


class Holdings(unittest.TestCase):
    """tasks/rlm_access_report.holdings_by_label, which needs no org."""

    @classmethod
    def setUpClass(cls):
        from tasks.rlm_access_report import holdings_by_label
        cls.fn = staticmethod(holdings_by_label)

    def test_a_packaged_custom_set_counts_as_put_there_by_a_package(self):
        from tasks.rlm_access_report import platform_owned
        owned = platform_owned({
            "license": {"L": {}},
            "permission_set": {"Std": {"custom": False, "namespace": None}, "Ours": {"custom": True, "namespace": None},
                               "pkg__Theirs": {"custom": True, "namespace": "pkg"}},
            "group": {"OurGroup": {"namespace": None}, "pkg__G": {"namespace": "pkg"}}})
        self.assertEqual(owned, {"license": ["L"], "permission_set": ["Std", "pkg__Theirs"], "group": ["pkg__G"]})

    def test_groups_sets_and_licenses_land_on_the_right_assignee(self):
        out = self.fn("U1", [{"Id": "U2", "Alias": "salesrep"}],
                      [{"AssigneeId": "U1", "PermissionSet": {"Name": "SetA"}, "PermissionSetGroup": None},
                       {"AssigneeId": "U1", "PermissionSet": {"Name": "SetA", "NamespacePrefix": "pkg"}},
                       {"AssigneeId": "U2", "PermissionSet": {"Name": "x", "NamespacePrefix": "no"},
                        "PermissionSetGroup": {"DeveloperName": "G", "NamespacePrefix": "ns"}}],
                      [{"AssigneeId": "U1", "PermissionSetLicense": {"DeveloperName": "Lic"}}])
        self.assertEqual(out[ac.RUNNING_USER],
                         {"license": ["Lic"], "permission_set": ["SetA", "pkg__SetA"], "group": []})
        self.assertEqual(out["salesrep"], {"license": [], "permission_set": [], "group": ["ns__G"]})

    def test_an_alias_that_is_the_running_user_gets_the_running_users_holdings(self):
        out = self.fn("U1", [{"Id": "U1", "Alias": "admin"}],
                      [{"AssigneeId": "U1", "PermissionSet": {"Name": "SetA"}}], [])
        self.assertEqual(out["admin"], out[ac.RUNNING_USER])

    def test_an_alias_is_matched_whatever_its_case_and_a_missing_one_is_left_out(self):
        out = self.fn("U1", [{"Id": "U2", "Alias": "rep"}],
                      [{"AssigneeId": "U2", "PermissionSet": {"Name": "SetA"}}], [], ["Rep", "nobody"])
        self.assertEqual(out["Rep"]["permission_set"], ["SetA"])
        self.assertNotIn("nobody", out)
        self.assertNotIn("rep", out)

    def test_a_shared_alias_holds_only_what_every_user_with_it_holds(self):
        out = self.fn("U1", [{"Id": "U2", "Alias": "rep"}, {"Id": "U3", "Alias": "rep"}],
                      [{"AssigneeId": "U2", "PermissionSet": {"Name": "Both"}},
                       {"AssigneeId": "U3", "PermissionSet": {"Name": "Both"}},
                       {"AssigneeId": "U2", "PermissionSet": {"Name": "OnlyOne"}}], [])
        self.assertEqual(out["rep"]["permission_set"], ["Both"])


if __name__ == "__main__":
    unittest.main()
