"""tasks/access_catalog.py and the shipped catalog and baseline: the logic behind report_org_access."""
import itertools
import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from tasks import access_catalog as ac  # noqa: E402
# Here, not in a test: once CumulusCI is imported (the task modules do) `tasks` no longer resolves new modules.
from tasks import rlm_access_assign as assign_task  # noqa: E402
import tasks  # noqa: E402
if str(REPO / "tasks") not in list(tasks.__path__):   # CumulusCI emptied it on import; put the repo's back
    tasks.__path__.append(str(REPO / "tasks"))
from tasks import rlm_recalculate_permission_set_groups as recalc_task  # noqa: E402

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

    def test_a_when_available_license_with_no_seat_is_a_skip_as_the_assign_task_treats_it(self):
        snap = snapshot()
        snap["available"]["license"]["TemplateLic"] = {"total": 1, "used": 1}
        snap["assigned"][ac.RUNNING_USER]["license"] = ["CoreLic"]
        report = self.report(dict(FLAGS, tso=True), snap)
        self.assertEqual(self.states(report)[("license", "TemplateLic")], "skipped_no_seat")
        self.assertNotIn("TemplateLic", [i["name"] for i in ac.attention(report)])

    def seat_snapshot(self):
        """GroupB (when_available) and SetA (required) each need the one-seat license OneSeat, which is full."""
        snap = snapshot()
        snap["available"]["license"]["OneSeat"] = {"total": 1, "used": 1}
        snap["available"]["group"]["GroupB"] = {"namespace": None, "licenses": ["OneSeat"]}
        snap["available"]["permission_set"]["SetA"] = {"custom": True, "licenses": ["OneSeat"]}
        return snap

    def test_a_set_or_group_whose_license_has_no_seat_reads_as_the_license_would(self):
        report = self.report(snap=self.seat_snapshot())
        s = self.states(report)
        self.assertEqual(s[("group", "GroupB")], "skipped_no_seat")          # when_available: a skip
        self.assertEqual(s[("permission_set", "SetA")], "no_seat")           # required: needs attention
        self.assertEqual(sorted(i["name"] for i in ac.attention(report) if i["state"] == "no_seat"), ["SetA"])

    def grant_states(self, change=None, hold=(), each=None, plain=None, plain_when=None, task="GrantGuidedSellingAccess", **options):
        """The sales rep's states for a step that gives PlatformSet, SetA and the license OmniLic, or nothing.

        `each` holds one list of licenses per user of the alias; `plain` is an ordinary step for SetA, before or after.
        """
        snap = snapshot()
        snap["available"]["license"]["OmniLic"] = {"total": 20, "used": 1}
        snap["available"]["permission_set"]["PlatformSet"]["licenses"] = ["OmniLic"]
        snap["assigned"]["salesrep"]["license"] = list(hold)
        if change:
            change(snap["available"])
        if each:
            snap["assigned"]["salesrep"]["each"] = [
                {"license": list(held), "permission_set": [], "group": []} for held in each]
        steps = {"r": {"steps": {2: {"task": "grant", "when": options.pop("when", None)}}}}
        if plain:
            steps["r"]["steps"][plain] = {"task": "assign_permission_sets", "when": plain_when,
                                          "options": {"api_names": ["SetA"], "user_alias": "salesrep"}}
            steps["r"]["steps"] = dict(sorted(steps["r"]["steps"].items()))
        definition = {"grant": {"class_path": f"tasks.x.{task}", "options": {
            "api_names": ["PlatformSet", "SetA"], "license": "OmniLic", "user_alias": "salesrep", **options}}}
        catalog = ac.load_catalog({"version": 1, "when_available": [
            {"kind": "permission_set", "reason": "r", "names": ["PlatformSet"]}]})
        report = ac.build_report(ac.collect_intent(steps, "r", {"gs": False}, {}, definition), catalog, snap)
        return {i["name"]: i["state"] for i in report["items"]}, [i["name"] for i in ac.attention(report)]

    def test_both_sets_of_the_grant_are_skipped_when_the_task_leaves_the_user_out(self):
        def full(available):
            available["license"]["OmniLic"]["used"] = 20

        both = ("PlatformSet", "SetA")
        for change, state in (
                (full, "skipped_no_seat"),
                (lambda available: available["license"].pop("OmniLic"), "skipped_absent"),
                (lambda available: available["permission_set"].pop("PlatformSet"), "skipped_absent")):
            with self.subTest(state=state):
                self.assertEqual(self.grant_states(change), (dict.fromkeys(both, state), []))
        # The task would give these: a free seat, or a seat the user already has. So a miss needs attention.
        for change, hold in ((None, ()), (full, ("OmniLic",))):
            with self.subTest(hold=hold):
                self.assertEqual(self.grant_states(change, hold), (dict.fromkeys(both, "not_assigned"), list(both)))
        # Of two users with the alias, one who holds the seat could be given the rest.
        self.assertEqual(self.grant_states(full, each=[[], ["OmniLic"]])[0]["SetA"], "not_assigned")
        self.assertEqual(self.grant_states(full, each=[[], []])[0]["SetA"], "skipped_no_seat")
        # An ordinary step would assign SetA whatever the grant does, before or after it, and with the grant off.
        off = "project_config.project__custom__gs"
        for plain, options in ((1, {}), (3, {}), (3, {"when": off})):
            with self.subTest(plain=plain, options=options):
                self.assertEqual(self.grant_states(full, plain=plain, **options)[0]["SetA"], "not_assigned")
        # One that is off assigns nothing, so the grant decides.
        self.assertEqual(self.grant_states(full, plain=1, plain_when=off)[0]["SetA"], "skipped_no_seat")
        # Only this task is all or nothing: another one with a license option assigns what it can.
        self.assertEqual(self.grant_states(full, task="AssignPermissionSets")[0]["SetA"], "not_assigned")
        # Without its license option the task fails, so nothing reads as skipped.
        self.assertEqual(self.grant_states(full, license=" ")[0]["SetA"], "not_assigned")
        # The seller's own set is this repository's to deploy, so without it the task fails.
        self.assertEqual(self.grant_states(lambda available: available["permission_set"].pop("SetA"))[0],
                         {"PlatformSet": "not_assigned", "SetA": "missing"})

    def test_a_full_license_the_user_already_holds_is_not_why_a_set_is_unassigned(self):
        snap = self.seat_snapshot()
        for holder in snap["assigned"].values():                             # SetA is also assigned to salesrep
            holder["license"].append("OneSeat")
        s = self.states(self.report(snap=snap))
        self.assertEqual(s[("group", "GroupB")], "not_assigned")
        self.assertEqual(s[("permission_set", "SetA")], "not_assigned")

    def test_a_shared_alias_is_a_seat_state_only_when_every_user_who_lacks_the_name_needs_a_seat(self):
        snap = self.seat_snapshot()
        nothing = {"license": [], "permission_set": [], "group": []}
        each = [dict(nothing), dict(nothing)]
        snap["assigned"]["salesrep"] = dict(nothing, each=each)

        def state():
            return {(i["name"], i["assignee"]): i["state"] for i in self.report(snap=snap)["items"]}[("SetA", "salesrep")]
        self.assertEqual(state(), "no_seat")            # neither holds the full license
        each[0]["license"] = ["OneSeat"]                # one could be assigned without a new seat
        self.assertEqual(state(), "not_assigned")
        each[1]["license"] = ["OneSeat"]
        self.assertEqual(state(), "not_assigned")

    def test_users_of_a_shared_alias_who_each_hold_the_license_of_a_different_item_are_not_blocked(self):
        snap = self.seat_snapshot()
        snap["available"]["license"]["OtherSeat"] = {"total": 1, "used": 1}
        snap["available"]["permission_set"] = {
            "a__SetA": {"name": "SetA", "namespace": "a", "custom": True, "licenses": ["OneSeat"]},
            "b__SetA": {"name": "SetA", "namespace": "b", "custom": True, "licenses": ["OtherSeat"]}}
        nothing = {"license": [], "permission_set": [], "group": []}
        each = [dict(nothing, license=["OneSeat"]), dict(nothing, license=["OtherSeat"])]
        snap["assigned"]["salesrep"] = dict(nothing, each=each)

        def state():
            return {(i["name"], i["assignee"]): i["state"] for i in self.report(snap=snap)["items"]}[("SetA", "salesrep")]
        self.assertEqual(state(), "not_assigned")       # each can take the item whose license they hold
        each[1]["license"] = []                         # the second user now needs a seat for either item
        self.assertEqual(state(), "not_assigned")       # the first is still assignable: the louder state
        each[0]["license"] = []
        self.assertEqual(state(), "no_seat")            # nobody who lacks it can be given any item
        each[0].update(permission_set=["a__SetA"], license=["OneSeat"])   # has it: not counted, though not blocked
        self.assertEqual(state(), "no_seat")

    def test_a_name_with_one_item_that_needs_no_full_license_is_not_a_seat_skip(self):
        snap = self.seat_snapshot()
        del snap["available"]["group"]["GroupB"]                             # only packaged items of that name
        snap["available"]["group"]["a__GroupB"] = {"name": "GroupB", "namespace": "a", "licenses": ["OneSeat"]}
        snap["available"]["group"]["b__GroupB"] = {"name": "GroupB", "namespace": "b", "licenses": []}
        self.assertEqual(self.states(self.report(snap=snap))[("group", "GroupB")], "not_assigned")
        snap["available"]["group"]["b__GroupB"]["licenses"] = ["OneSeat"]
        self.assertEqual(self.states(self.report(snap=snap))[("group", "GroupB")], "skipped_no_seat")

    def test_a_license_with_a_free_seat_or_one_the_org_does_not_list_is_not_a_seat_skip(self):
        snap = self.seat_snapshot()
        snap["available"]["license"]["OneSeat"] = {"total": 2, "used": 1}
        self.assertEqual(self.states(self.report(snap=snap))[("group", "GroupB")], "not_assigned")
        del snap["available"]["license"]["OneSeat"]
        self.assertEqual(self.states(self.report(snap=snap))[("group", "GroupB")], "not_assigned")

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
        held = {"on_demand": {"kind": "license", "names": ["Typo"]}}        # a set some other flow's step names
        self.assertEqual(ac.build_report(intent_of(), cat, snapshot(), held)["catalog_names_no_step_assigns"], [])
        other = {"on_demand": {"kind": "group", "names": ["Typo"]}}         # same name, another kind
        self.assertEqual(ac.build_report(intent_of(), cat, snapshot(), other)["catalog_names_no_step_assigns"],
                         ["license:Typo"])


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

    def test_a_seat_skip_is_saved_and_compared_and_an_older_baseline_without_the_key_still_reads(self):
        without_seat = BuildReport().report(snap=BuildReport().seat_snapshot())
        saved = ac.to_baseline(without_seat, "ent")
        self.assertEqual(saved["skipped_no_seat"], ["group:GroupB"])
        self.assertEqual(saved["version"], 1)
        self.assertFalse(ac.differs(ac.compare_baseline(without_seat, saved)))
        diff = ac.compare_baseline(self.report, saved)                       # the seat is free again
        self.assertEqual(diff["no_longer_without_seat"], ["group:GroupB"])
        self.assertEqual(self.baseline["skipped_no_seat"], [])
        self.assertEqual(ac.compare_baseline(without_seat, self.baseline)["newly_without_seat"], ["group:GroupB"])
        older = {k: v for k, v in saved.items() if k != "skipped_no_seat"}   # written before the key existed
        older["skipped_absent"] = ac.to_baseline(without_seat, "")["skipped_absent"]
        diff = ac.compare_baseline(without_seat, older)
        self.assertEqual((diff["newly_without_seat"], diff["no_longer_without_seat"]), ([], []))
        with self.assertRaisesRegex(ac.CatalogError, "skipped_no_seat must be a list"):
            ac.compare_baseline(self.report, dict(saved, skipped_no_seat="group:GroupB"))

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
        data = yaml.safe_load((REPO / "config" / "access_catalog.yml").read_text())
        cls.catalog = ac.load_catalog(data)
        cls.flags = cls.cci["project"]["custom"]
        cls.intent = ac.collect_intent(cls.cci["flows"], "prepare_rlm_org", cls.flags,
                                       {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"},
                                       cls.cci["tasks"], ac.load_sets(data, cls.catalog))

    def test_every_assignment_step_condition_can_be_evaluated(self):
        self.assertEqual([e["name"] for e in self.intent if e["runs"] is ac.UNKNOWN], [])

    ON_DEMAND = ("prepare_promotions",)     # flows with an assignment step that prepare_rlm_org never calls

    def test_every_when_available_name_is_assigned_by_some_step(self):
        data = yaml.safe_load((REPO / "config" / "access_catalog.yml").read_text())
        org = {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"}
        named = {(e["kind"], e["name"]) for e in self.intent}
        for flow in self.ON_DEMAND:
            own = ac.collect_intent(self.cci["flows"], flow, self.flags, org, self.cci["tasks"],
                                    ac.load_sets(data, self.catalog))
            self.assertTrue(own, flow)                                      # the flow still assigns something
            self.assertFalse({(e["kind"], e["name"]) for e in own} & named, flow)   # and only names of its own
            named |= {(e["kind"], e["name"]) for e in own}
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

    def test_a_set_assigned_only_where_the_org_has_it_is_when_available_in_the_catalog(self):
        optional = {n for f in self.cci["flows"].values() for s in (f.get("steps") or {}).values()
                    if isinstance(s, dict) and s.get("task") == "assign_permission_sets_if_present"
                    for n in (s.get("options") or {}).get("api_names") or []}
        self.assertTrue(optional)
        for name in optional:
            self.assertEqual(self.catalog["permission_set"].get(name, {}).get("tier"), "when_available", name)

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

    def test_a_groups_licenses_are_those_of_its_permission_sets_that_are_permission_set_licenses(self):
        from tasks.rlm_access_report import group_license_names
        rows = [{"PermissionSetGroup": {"DeveloperName": "G", "NamespacePrefix": None}, "PermissionSet": {"LicenseId": "L2"}},
                {"PermissionSetGroup": {"DeveloperName": "G", "NamespacePrefix": None}, "PermissionSet": {"LicenseId": "L1"}},
                {"PermissionSetGroup": {"DeveloperName": "G", "NamespacePrefix": None}, "PermissionSet": {"LicenseId": "UL"}},
                {"PermissionSetGroup": {"DeveloperName": "G", "NamespacePrefix": "pkg"}, "PermissionSet": {"LicenseId": "L1"}},
                {"PermissionSetGroup": {"DeveloperName": "H", "NamespacePrefix": None}, "PermissionSet": {"LicenseId": None}},
                {"PermissionSetGroup": None, "PermissionSet": None}]
        self.assertEqual(group_license_names(rows, {"L1": "One", "L2": "Two"}),
                         {"G": ["One", "Two"], "pkg__G": ["One"]})          # UL is a user license: no seats here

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

    def test_users_sharing_an_alias_may_hold_different_packaged_items_of_one_name(self):
        # The assign task leaves both alone (each holds an item the name stands for), so the report
        # must read the alias as holding it; a user holding neither still shows.
        rows = [{"AssigneeId": "U2", "PermissionSet": {"Name": "SetA", "NamespacePrefix": "pkgA"}},
                {"AssigneeId": "U3", "PermissionSet": {"Name": "SetA", "NamespacePrefix": "pkgB"}}]
        users = [{"Id": "U2", "Alias": "rep"}, {"Id": "U3", "Alias": "rep"}]
        available = {"pkgA__SetA": {"name": "SetA"}, "pkgB__SetA": {"name": "SetA"}}
        entry = {"kind": "permission_set", "name": "SetA", "assignee": "rep", "runs": True}
        catalog = ac.load_catalog({"version": 1})

        def state(set_rows):
            snap = {"available": {"license": {}, "permission_set": available, "group": {}},
                    "assigned": self.fn("U1", users, set_rows, [])}
            return ac._state(entry, snap, catalog)

        out = self.fn("U1", users, rows, [])
        self.assertEqual(out["rep"]["permission_set"], [])          # no one item is held by both
        self.assertEqual([h["permission_set"] for h in out["rep"]["each"]], [["pkgA__SetA"], ["pkgB__SetA"]])
        self.assertEqual(state(rows), "assigned")
        self.assertEqual(state(rows[:1]), "not_assigned")           # the second user holds neither
        plan = ac.plan_assignments("permission_set", ["SetA"], catalog,
                                   {k: {**v, "id": k} for k, v in available.items()},
                                   [("rep", "U2"), ("rep", "U3")], {"U2": ["pkgA__SetA"], "U3": ["pkgB__SetA"]})
        self.assertEqual(plan["assign"], [])                        # and the assign task agrees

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


SETS_FILE = {"version": 1,
             "when_available": [{"kind": "license", "reason": "r", "names": ["TemplateLic"]}],
             "implied": [{"kind": "license", "reason": "r", "names": ["Brought"]}],
             "sets": {"core": {"kind": "license", "names": ["CoreLic", "TemplateLic"]},
                      "groups": {"kind": "group", "names": ["GroupA"]}}}


class SetsTest(unittest.TestCase):
    def setUp(self):
        self.catalog = ac.load_catalog(SETS_FILE)
        self.sets = ac.load_sets(SETS_FILE, self.catalog)

    def test_sets_load_with_kind_and_names(self):
        self.assertEqual(self.sets["core"], {"kind": "license", "names": ["CoreLic", "TemplateLic"]})
        self.assertEqual(ac.load_sets({"version": 1}, ac.load_catalog({"version": 1})), {})

    def test_bad_sets_are_refused(self):
        bad = [
            {"sets": []},
            {"sets": {"a": {"kind": "nope", "names": ["X"]}}},
            {"sets": {"a": {"kind": "license", "names": []}}},
            {"sets": {"a": {"kind": "license", "names": ["X", "X"]}}},
            {"sets": {"a": {"kind": "license", "names": ["X"], "when": "tso"}}},
            {"sets": {"a": {"kind": "license", "names": [None]}}},
            # Two keys that differ only in surrounding spaces would overwrite one another.
            {"sets": {"a": {"kind": "license", "names": ["X"]}, " a": {"kind": "group", "names": ["Y"]}}},
            # A name the catalog says no step assigns cannot be in a set.
            {"sets": {"a": {"kind": "license", "names": ["Brought"]}}},
        ]
        for extra in bad:
            data = {**SETS_FILE, **extra}
            with self.subTest(extra=extra), self.assertRaises(ac.CatalogError):
                ac.load_sets(data, ac.load_catalog(data))

    def test_a_catalog_file_that_gives_a_key_twice_is_refused(self):
        import tempfile
        from tasks.rlm_access_report import read_catalog
        good = "version: 1\nsets:\n  a:\n    kind: license\n    names: [X]\n"
        bad = [good + "  a:\n    kind: group\n    names: [Y]\n",          # the same set twice
               good + "sets:\n  b:\n    kind: group\n    names: [Y]\n",   # the same top-level key twice
               good + "  ' a':\n    kind: group\n    names: [Y]\n"]        # differing only in spaces
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.yml"
            path.write_text(good)
            self.assertEqual(read_catalog(path)[1], {"a": {"kind": "license", "names": ["X"]}})
            for text in bad:
                path.write_text(text)
                with self.subTest(text=text), self.assertRaisesRegex(ac.CatalogError, "twice"):
                    read_catalog(path)
            # The parse itself is unchanged: merge keys, anchors and a recursive anchor still read.
            from tasks.rlm_access_report import _load_yaml_without_repeated_keys as load
            import yaml
            for text in ("b: &b {a: 1}\nx:\n  <<: *b\n  a: 2\n", "a: &a {b: *a}\n", "", "- 1\n- {a: 1}\n",
                         "1: x\n'1': y\n"):
                with self.subTest(text=text):
                    self.assertEqual(repr(load(text)), repr(yaml.safe_load(text)))

    def test_a_set_step_states_intent_like_an_api_names_step(self):
        tasks = {"assign_org_access": {"class_path": "tasks.rlm_access_assign.AssignOrgAccess"}}
        f = {"r": {"steps": {
            1: {"task": "assign_org_access", "options": {"access_set": "core"}},
            2: {"task": "assign_org_access", "when": "project_config.project__custom__tso",
                "options": {"access_set": "groups", "user_alias": "salesrep"}}}}}
        got = {(e["kind"], e["name"], e["assignee"], e["runs"])
               for e in ac.collect_intent(f, "r", {"tso": False}, {}, tasks, self.sets)}
        self.assertEqual(got, {("license", "CoreLic", ac.RUNNING_USER, True),
                               ("license", "TemplateLic", ac.RUNNING_USER, True),
                               ("group", "GroupA", "salesrep", False)})

    def test_a_step_naming_several_aliases_has_one_assignee_for_each(self):
        tasks = {"assign_org_access": {"class_path": "tasks.rlm_access_assign.AssignOrgAccess"}}
        for aliases in (["rep", "admin"], "rep, admin", ["rep", "admin", "rep"], ["rep,admin"], " rep ,, admin "):
            f = {"r": {"steps": {1: {"task": "assign_org_access",
                                     "options": {"access_set": "groups", "user_alias": aliases}}}}}
            got = [(e["name"], e["assignee"]) for e in ac.collect_intent(f, "r", {}, {}, tasks, self.sets)]
            with self.subTest(aliases=aliases):
                self.assertEqual(got, [("GroupA", "admin"), ("GroupA", "rep")])

    def test_a_step_naming_no_known_set_is_refused(self):
        tasks = {"assign_org_access": {"class_path": "tasks.rlm_access_assign.AssignOrgAccess"}}
        for options in ({"access_set": "nope"}, {}, {"access_set": ["core"]}):
            f = {"r": {"steps": {1: {"task": "assign_org_access", "options": options}}}}
            with self.subTest(options=options), self.assertRaises(ac.CatalogError):
                ac.collect_intent(f, "r", {}, {}, tasks, self.sets)
            with self.subTest(options=options, sets=None), self.assertRaises(ac.CatalogError):
                ac.collect_intent(f, "r", {}, {}, tasks)

    def test_plan_splits_assign_held_skipped_missing(self):
        available = {"CoreLic": {"id": "L1", "name": "CoreLic"}}
        users = [(ac.RUNNING_USER, "U1"), ("salesrep", "U2")]
        plan = ac.plan_assignments("license", ["CoreLic", "TemplateLic", "Gone"], self.catalog, available,
                                   users, {"U1": {"L1"}})
        self.assertEqual([(r["name"], r["user_id"]) for r in plan["held"]], [("CoreLic", "U1")])
        self.assertEqual([(r["name"], r["user_id"], r["record_id"]) for r in plan["assign"]],
                         [("CoreLic", "U2", "L1")])
        self.assertEqual(plan["skipped"], ["TemplateLic"])   # when_available and absent
        self.assertEqual(plan["missing"], ["Gone"])          # required and absent

    def test_a_name_held_through_one_namespace_is_not_granted_again_through_another(self):
        catalog = {"license": {}, "permission_set": {"SetA": {"tier": "required"}}, "group": {}}
        available = {"pkgA__SetA": {"id": "0PSA", "name": "SetA"}, "pkgB__SetA": {"id": "0PSB", "name": "SetA"}}
        plan = ac.plan_assignments("permission_set", ["SetA"], catalog, available,
                                   [("u1", "005A"), ("u2", "005B")], {"005A": {"0PSA"}})
        self.assertEqual([(r["user"], r["identity"]) for r in plan["held"]], [("u1", "pkgA__SetA")])
        self.assertEqual([(r["user"], r["identity"]) for r in plan["assign"]],
                         [("u2", "pkgA__SetA"), ("u2", "pkgB__SetA")])

    def test_plan_prefers_the_local_item_over_a_packaged_one_of_the_same_name(self):
        catalog = ac.load_catalog({"version": 1})
        available = {"SetA": {"id": "P1", "name": "SetA"}, "pkg__SetA": {"id": "P2", "name": "SetA"},
                     "pkg__Only": {"id": "P3", "name": "Only"}}
        plan = ac.plan_assignments("permission_set", ["SetA", "Only", "pkg__SetA"], catalog, available,
                                   [(ac.RUNNING_USER, "U1")], {})
        self.assertEqual([(r["name"], r["record_id"]) for r in plan["assign"]],
                         [("SetA", "P1"), ("Only", "P3"), ("pkg__SetA", "P2")])

    def test_bare_name(self):
        self.assertEqual(ac.bare_name("pkg__SetA"), "SetA")
        self.assertEqual(ac.bare_name("RLM_SetA"), "RLM_SetA")


class AssignTaskHelpersTest(unittest.TestCase):
    """The pure parts of tasks/rlm_access_assign.py."""

    @classmethod
    def setUpClass(cls):
        cls.mod = assign_task
        cls.catalog = ac.load_catalog(SETS_FILE)

    def test_available_items_are_keyed_as_the_catalog_names_them(self):
        self.assertEqual(self.mod.available_items("license", [{"Id": "L1", "DeveloperName": "CoreLic"}]),
                         {"CoreLic": {"id": "L1", "name": "CoreLic"}})
        rows = [{"Id": "P1", "Name": "SetA", "NamespacePrefix": None},
                {"Id": "P2", "Name": "SetA", "NamespacePrefix": "pkg"}]
        self.assertEqual(sorted(self.mod.available_items("permission_set", rows)), ["SetA", "pkg__SetA"])
        self.assertEqual(self.mod.available_items("group", [{"Id": "G1", "DeveloperName": "GroupA",
                                                             "NamespacePrefix": None}]),
                         {"GroupA": {"id": "G1", "name": "GroupA"}})

    def test_results_sort_into_inserted_no_seat_and_refused(self):
        rows = [{"name": n, "user": ac.RUNNING_USER} for n in ("CoreLic", "CoreLic", "TemplateLic", "CoreLic", "X")]
        limit = [{"statusCode": "LICENSE_LIMIT_EXCEEDED", "message": "none left"}]
        results = [{"success": True, "errors": []},
                   {"success": False, "errors": [{"statusCode": "DUPLICATE_VALUE", "message": "dup"}]},
                   {"success": False, "errors": limit},
                   {"success": False, "errors": limit},
                   {"success": False, "errors": []}]
        inserted, no_seat, refused = self.mod.sort_results(rows, results, "license", self.catalog)
        self.assertEqual(len(inserted), 2)                                   # a duplicate is already held
        self.assertEqual([r["name"] for r in no_seat], ["TemplateLic"])      # when_available only
        self.assertEqual([r["name"] for r in refused], ["CoreLic", "X"])     # a required license with no seat fails
        self.assertIn("LICENSE_LIMIT_EXCEEDED: none left", refused[0]["error"])
        self.assertEqual(refused[1]["error"], "no reason given")

    def test_a_seat_limit_on_a_set_or_group_is_a_skip_only_for_a_when_available_name(self):
        limit = {"statusCode": "LICENSE_LIMIT_EXCEEDED", "message": "all in use", "fields": ["PermissionSetId"]}
        other = {"statusCode": "FIELD_INTEGRITY_EXCEPTION", "message": "the user license doesn't allow it"}
        answers = {"permission_set": [limit], "group": [limit, other]}       # as the org answers for each kind
        catalog = ac.load_catalog({"version": 1, "when_available": [
            {"kind": kind, "reason": "r", "names": ["Optional"]} for kind in answers]})
        for kind, errors in answers.items():
            rows = [{"name": n, "user": ac.RUNNING_USER} for n in ("Optional", "Required")]
            inserted, no_seat, refused = self.mod.sort_results(
                rows, [{"success": False, "errors": errors}] * 2, kind, catalog)
            self.assertEqual(inserted, [], kind)
            self.assertEqual([r["name"] for r in no_seat], ["Optional"], kind)
            self.assertIn("LICENSE_LIMIT_EXCEEDED: all in use", no_seat[0]["error"], kind)
            self.assertEqual([r["name"] for r in refused], ["Required"], kind)

    def test_the_limit_code_beside_an_unmeasured_code_or_a_lone_integrity_code_is_a_refusal(self):
        catalog = ac.load_catalog({"version": 1, "when_available": [
            {"kind": "group", "reason": "r", "names": ["Optional"]}]})
        rows = [{"name": "Optional", "user": ac.RUNNING_USER}] * 2
        results = [{"success": False, "errors": [{"statusCode": "LICENSE_LIMIT_EXCEEDED", "message": "m"},
                                                 {"statusCode": "INSUFFICIENT_ACCESS", "message": "n"}]},
                   {"success": False, "errors": [{"statusCode": "FIELD_INTEGRITY_EXCEPTION", "message": "o"}]}]
        inserted, no_seat, refused = self.mod.sort_results(rows, results, "group", catalog)
        self.assertEqual((inserted, no_seat, len(refused)), ([], [], 2))
        both = [{"success": False, "errors": results[0]["errors"][:1] + results[1]["errors"]}]
        for kind in ("license", "permission_set"):                           # the pair is a group's answer only
            catalog = ac.load_catalog({"version": 1, "when_available": [
                {"kind": kind, "reason": "r", "names": ["Optional"]}]})
            self.assertEqual(len(self.mod.sort_results(rows[:1], both, kind, catalog)[2]), 1, kind)

    def test_neither_task_takes_a_catalog_option(self):
        from tasks.rlm_access_report import ReportOrgAccess
        self.assertNotIn("catalog", self.mod.AssignOrgAccess.task_options)
        self.assertNotIn("catalog", ReportOrgAccess.task_options)             # one catalog for the steps and the report


class ShippedSetsTest(unittest.TestCase):
    """cumulusci.yml and the shipped catalog agree about every set a step names."""

    @classmethod
    def setUpClass(cls):
        cls.cci = yaml.safe_load((REPO / "cumulusci.yml").read_text())
        data = yaml.safe_load((REPO / "config" / "access_catalog.yml").read_text())
        cls.sets = ac.load_sets(data, ac.load_catalog(data))

    def _steps(self):
        for flow_name, flow in self.cci["flows"].items():
            for number, step in (flow.get("steps") or {}).items():
                if isinstance(step, dict) and (step.get("options") or {}).get("access_set"):
                    yield f"{flow_name}/{number}", step

    def test_every_step_names_a_set_of_the_right_kind(self):
        seen = set()
        for where, step in self._steps():
            name = step["options"]["access_set"]
            seen.add(name)
            with self.subTest(step=where):
                self.assertIn(name, self.sets)
                if step["task"] == "recalculate_permission_set_groups":
                    self.assertEqual(self.sets[name]["kind"], "group")
                else:
                    self.assertEqual(step["task"], "assign_org_access")
        self.assertEqual(seen, set(self.sets), "a set no step assigns, or a step with no set")

    def test_no_platform_list_is_left_in_cumulusci_yml(self):
        custom = self.cci["project"]["custom"]
        self.assertEqual([k for k in custom if k.startswith("rlm_") and k.endswith("_api_names")], [])
        self.assertNotIn("psg_tso", custom)

    def _runs_without(self, flag, when):
        """Whether a step with this `when:` can run with `flag` off, whatever its other flags are."""
        custom = self.cci["project"]["custom"]
        others = sorted(set(re.findall(r"project__custom__(\w+)", when or "")) - {flag})
        return any(ac.evaluate_when(when, {**custom, **dict(zip(others, values)), flag: False}, ORG) is not False
                   for values in itertools.product((False, True), repeat=len(others)))

    def test_every_step_assigning_a_post_utils_permission_set_requires_utils(self):
        """post_utils deploys only with utils on: assigning one of its sets without it fails the build."""
        shipped = {f.name.split(".")[0] for f in
                   (REPO / "unpackaged" / "post_utils" / "permissionsets").glob("*.permissionset-meta.xml")}
        assigned, loose = set(), []
        for flow_name, flow in self.cci["flows"].items():
            for number, step in (flow.get("steps") or {}).items():
                if not isinstance(step, dict) or not step.get("task"):
                    continue
                where = f"{flow_name}/{number}"
                kind, names = ac._step_assigns(step["task"], step.get("options") or {}, self.cci["tasks"],
                                                self.sets, where)
                hits = shipped & set(names) if kind == "permission_set" else set()
                if not hits:
                    continue
                assigned |= hits
                if self._runs_without("utils", step.get("when")):
                    loose.append((where, sorted(hits), step.get("when")))
        self.assertEqual(loose, [])
        self.assertEqual(assigned, shipped, "a post_utils permission set no step assigns")

    APPROVALS = REPO / "unpackaged" / "post_approvals"

    def _approvals_only_fields(self):
        """Object.Field of each field post_approvals ships and no other deployed folder does."""
        def fields(root):
            return {f"{f.parent.parent.name}.{f.name.split('.')[0]}" for f in root.rglob("*.field-meta.xml")}
        others = set().union(fields(REPO / "force-app"), *(
            fields(d) for d in (REPO / "unpackaged").iterdir() if d.is_dir() and d != self.APPROVALS))
        return fields(self.APPROVALS) - others

    def test_every_step_with_approvals_content_requires_approvals(self):
        """The approvals metadata deploys only with approvals on: a step that deploys, loads or assigns
        anything that needs it must require the flag, and none may ask for quantumbit as well."""
        shipped = {f.name.split(".")[0] for f in (self.APPROVALS / "permissionsets").glob("*.xml")}
        content = ("unpackaged/post_approvals", "/qb-approvals", "context_plans/Approvals/",
                   "approval_flags.json", "assignApproverGroupMembers")
        seen, loose = set(), []
        for flow_name, flow in self.cci["flows"].items():
            for number, step in (flow.get("steps") or {}).items():
                if not isinstance(step, dict) or not step.get("task"):
                    continue
                where, when = f"{flow_name}/{number}", step.get("when")
                task = self.cci["tasks"].get(step["task"]) or {}
                options = {**(task.get("options") or {}), **(step.get("options") or {})}
                kind, names = ac._step_assigns(step["task"], step.get("options") or {}, self.cci["tasks"],
                                                self.sets, where)
                hits = shipped & set(names) if kind == "permission_set" else set()
                if not hits and (any(c in str(v) for v in options.values() for c in content)
                                 or str(task.get("class_path")).endswith(".CreateApprovalEmailTemplates")):
                    hits = {step["task"]}
                if hits:
                    seen |= hits
                    # activate_and_deploy_expression_sets runs on every build; its overlay follows the flag.
                    if options.get("apply_overlay") == "$project_config.project__custom__approvals":
                        continue
                    if self._runs_without("approvals", when) or "quantumbit" in when:
                        loose.append((where, sorted(hits), when))
        self.assertEqual(loose, [])
        self.assertLessEqual(shipped | {
            "deploy_post_approvals", "create_approval_email_templates", "insert_qb_approvals_data",
            "apply_context_approvals", "apply_approval_flags_overlay", "assign_approver_group_members",
            "activate_and_deploy_expression_sets",
        }, seen, "an approvals set no step assigns, or a step the scan no longer sees")

    def test_the_build_writes_the_approval_steps_before_the_procedure_is_activated(self):
        """The activation deploy carries the approval steps, so their fields and context tags come first and
        no later step rewrites the procedure through Connect (a second activation, minutes per build)."""
        steps = [task for task, _, _ in self._build_steps()]
        order = ["deploy_expression_sets", "deploy_post_approvals", "apply_context_approvals",
                 "activate_and_deploy_expression_sets", "create_procedure_plan_definition"]
        self.assertEqual([steps.count(task) for task in order], [1] * len(order))
        self.assertEqual(sorted(order, key=steps.index), order)
        self.assertEqual([t for t in steps if str((self.cci["tasks"].get(t) or {}).get("class_path")).endswith(
            (".ApplyExpressionSetOverlay", ".ImportExpressionSet"))], [])
        # An org that is already built still gets both writes from one flow.
        self.assertEqual([task for task, _, _ in self._build_steps("prepare_approvals_pricing")],
                         ["apply_context_approvals", "apply_approval_flags_overlay"])
        overlays = {self.cci["tasks"][t]["options"]["overlay_file"]
                    for t in ("activate_and_deploy_expression_sets", "apply_approval_flags_overlay")}
        self.assertEqual(len(overlays), 1, "a build and a rerun must apply the same overlay")

    def test_no_permission_set_outside_post_approvals_grants_an_approvals_only_field(self):
        """Such a set deploys with approvals off too, and names a field that build doesn't have."""
        fields = self._approvals_only_fields()
        self.assertIn("Quote.RLM_Approval_Status__c", fields)
        self.assertNotIn("Quote.RLM_Account_Name__c", fields)  # post_docgen ships it too
        found = {}
        for root in ("force-app", "unpackaged", "templates"):
            for path in (REPO / root).rglob("*.xml"):
                if path.name.endswith((".permissionset-meta.xml", ".profile-meta.xml")) \
                        and self.APPROVALS not in path.parents:
                    named = set(re.findall(r"<field>([^<]+)</field>", path.read_text(encoding="utf-8"))) & fields
                    if named:
                        found[str(path.relative_to(REPO))] = sorted(named)
        self.assertEqual(found, {})

    DOCGEN = REPO / "unpackaged" / "post_docgen"

    @staticmethod
    def _shipped_names(bundle):
        """Name of each component a bundle ships, as a grant names it: Object.Field for a field. Standard objects are
        left out, since they exist without the bundle that customizes them."""
        names = set()
        for f in bundle.rglob("*-meta.xml"):
            name = re.sub(r"\.[A-Za-z]+-meta\.xml$", "", f.name)
            if f.parent.name == "fields":
                name = f"{f.parent.parent.name}.{name}"
            if not f.name.endswith(".object-meta.xml") or re.search(r"__\w+$", name):
                names.add(name)
        return names

    def test_no_grant_outside_post_docgen_needs_docgen(self):
        """A permission set, group or profile that names what a build doesn't have fails its deploy. Outside post_docgen
        one may name a docgen component only if force-app or its own bundle ships that component too."""
        docgen = self._shipped_names(self.DOCGEN) - self._shipped_names(REPO / "force-app")
        self.assertLessEqual({"Quote.RLM_Sales_Rep_Name__c", "Quote.RLM_Account_Name__c", "RLM_DocumentGenerationCreate",
                              "RLM_Quote_Doc_Gen_wAttachments", "RLM_DocGen"}, docgen)
        self.assertNotIn("QuoteLineItem.RLM_ProductName__c", docgen)  # force-app ships it too
        kinds = tuple(f".{k}-meta.xml" for k in
                      ("permissionset", "permissionsetgroup", "mutingpermissionset", "profile"))
        bundles = [d for d in (REPO / "unpackaged").iterdir() if d.is_dir() and d != self.DOCGEN]
        found, scanned = {}, set()
        for root in bundles + [REPO / "force-app", REPO / "templates" / "profiles"]:
            own = self._shipped_names(root)
            for path in (f for f in root.rglob("*") if f.name.endswith(kinds)):
                scanned.add(path.name)
                named = {(e.text or "").strip() for e in ET.parse(path).iter()} & (docgen - own)
                if named:
                    found[str(path.relative_to(REPO))] = sorted(named)
        self.assertIn("RLM_QuantumBit_Sales_Representative.permissionset-meta.xml", scanned)
        # Grants also reach a package as text: a profile patch, or a fragment spliced in when a flag is on.
        texts = {str(p.relative_to(REPO)): p.read_text(encoding="utf-8")
                 for p in (REPO / "templates" / "profiles").rglob("*.yml") if p.parent.name != "docgen"}
        for name, task in self.cci["tasks"].items():
            for fragment in (task.get("options") or {}).get("fragments") or []:
                if fragment.get("flag") != "docgen":
                    texts[f"{name}: {fragment['path']}"] = fragment["text"]
        self.assertTrue(any(k.startswith("deploy_post_prm") for k in texts))
        for where, text in texts.items():
            named = set(re.findall(r"[\w.]+", text)) & docgen
            if named:
                found[where] = sorted(named)
        self.assertEqual(found, {})

    def test_docgen_set_reads_every_docgen_field_and_edits_none(self):
        """The persona reads the seller and sales rep name fields only through this set, so a field added to
        the bundle has to be added to the set."""
        root = ET.parse(self.DOCGEN / "permissionsets" / "RLM_DocGen.permissionset-meta.xml").getroot()
        ns = {"m": "http://soap.sforce.com/2006/04/metadata"}
        grants = {g.findtext("m:field", None, ns): (g.findtext("m:readable", None, ns), g.findtext("m:editable", None, ns))
                  for g in root.findall("m:fieldPermissions", ns)}
        fields = {f"{f.parent.parent.name}.{f.name.split('.')[0]}" for f in self.DOCGEN.rglob("*.field-meta.xml")}
        self.assertEqual(grants, {f: ("true", "false") for f in fields})

    def _build_steps(self, flow="prepare_rlm_org"):
        """(task, step options, `when:`) of each task step of a build, in run order. A `when:` on a step
        that calls a flow is left out, because CumulusCI drops it."""
        for _, step in sorted(self.cci["flows"][flow]["steps"].items(), key=lambda kv: float(kv[0])):
            if step.get("flow") and step["flow"] != "None":
                yield from self._build_steps(step["flow"])
            elif step.get("task") and step["task"] != "None":
                yield step["task"], step.get("options") or {}, step.get("when")

    def test_the_license_two_core_groups_need_is_assigned_first_on_every_build(self):
        """The platform adds UseTemplatedApp to RLM_RCB and RLM_RMI, and no member's own license allows
        it. A flag on this step left the admin without both groups when the flag was off."""
        self.assertIn("EinsteinAnalyticsPlusPsl", self.sets["analytics_licenses"]["names"])
        steps = list(self._build_steps())
        at = {name: [i for i, (task, options, _) in enumerate(steps)
                     if task == "assign_org_access" and options.get("access_set") == name]
              for name in ("analytics_licenses", "core_groups")}
        self.assertEqual([len(v) for v in at.values()], [1, 1])
        self.assertLess(at["analytics_licenses"][0], at["core_groups"][0])
        for name in ("analytics_licenses", "core_groups"):
            with self.subTest(access_set=name):
                _, options, when = steps[at[name][0]]
                self.assertIsNone(when)
                self.assertNotIn("tolerant", options)

    def test_the_sales_rep_persona_gets_the_docgen_set_exactly_when_both_flags_are_on(self):
        steps = list(self._build_steps())
        at = {name: [i for i, (task, _, _) in enumerate(steps) if task == name]
              for name in ("deploy_post_docgen", "create_personas_sales_rep_user")}
        self.assertEqual([len(v) for v in at.values()], [1, 1])
        assigned = [i for i, (task, options, _) in enumerate(steps) if options.get("user_alias") == "salesrep"
                    and "RLM_DocGen" in ac._step_assigns(task, options, self.cci["tasks"], self.sets, task)[1]]
        self.assertEqual(len(assigned), 1, "the persona user is not given RLM_DocGen, or is given it twice")
        self.assertLess(max(at["deploy_post_docgen"] + at["create_personas_sales_rep_user"]), assigned[0])

        def runs(index, flags):
            return ac.evaluate_when(steps[index][2], {**self.cci["project"]["custom"], **flags}, ORG) is True
        names = sorted(set(re.findall(r"project__custom__(\w+)", steps[assigned[0]][2] or ""))
                       | {"personas", "docgen"})
        for values in itertools.product((False, True), repeat=len(names)):
            flags = dict(zip(names, values))
            self.assertEqual(runs(assigned[0], flags), flags["personas"] and flags["docgen"], flags)
            if runs(assigned[0], flags):
                self.assertTrue(runs(at["deploy_post_docgen"][0], flags), flags)

    def test_the_sales_rep_persona_gets_the_quote_creation_set_exactly_when_partner_pricing_is_on(self):
        """Without it the New Quote button fails for the persona. RLM_PRM_Pricing, which also lets its holder
        change an account's reseller and a line's partner prices, stays with the running user."""
        steps = list(self._build_steps())
        at = {name: [i for i, (task, _, _) in enumerate(steps) if task == name]
              for name in ("deploy_post_prm_pricing_permissionsets", "create_personas_sales_rep_user")}
        self.assertEqual([len(v) for v in at.values()], [1, 1])
        given = {}
        for i, (task, options, _) in enumerate(steps):
            if options.get("user_alias") == "salesrep":
                for name in ac._step_assigns(task, options, self.cci["tasks"], self.sets, task)[1]:
                    given.setdefault(name, []).append(i)
        self.assertNotIn("RLM_PRM_Pricing", given)
        self.assertEqual(len(given.get("RLM_PRM_QuoteCreation", [])), 1, "the persona user is not given the set once")
        step = given["RLM_PRM_QuoteCreation"][0]
        self.assertLess(max(at["deploy_post_prm_pricing_permissionsets"] + at["create_personas_sales_rep_user"]), step)

        def runs(index, flags):
            return ac.evaluate_when(steps[index][2], {**self.cci["project"]["custom"], **flags}, ORG) is True
        needed = {"personas", "prm", "prm_pricing"}
        names = sorted(set(re.findall(r"project__custom__(\w+)", steps[step][2] or "")) | needed)
        for values in itertools.product((False, True), repeat=len(names)):
            flags = dict(zip(names, values))
            self.assertEqual(runs(step, flags), all(flags[n] for n in needed), flags)
            if runs(step, flags):
                self.assertTrue(runs(at["deploy_post_prm_pricing_permissionsets"][0], flags), flags)

    def test_the_sales_rep_persona_gets_guided_selling_when_the_build_has_a_script(self):
        """One step gives the license, the two sets and the group, because any part alone is no use.
        RLM_Guided_Selling, which lets its holder edit products' answers, stays with the running user."""
        steps = list(self._build_steps())
        at = {name: [i for i, (task, _, _) in enumerate(steps) if task == name]
              for name in ("deploy_post_guidedselling", "deploy_post_guidedselling_access",
                           "deploy_post_manufacturing_guidedselling", "deploy_post_qb_guidedselling",
                           "create_personas_sales_rep_user", "grant_guided_selling_access")}
        self.assertEqual([len(v) for v in at.values()], [1] * 6)
        step, shipped = at["grant_guided_selling_access"][0], at["deploy_post_guidedselling_access"][0]
        self.assertLess(max(shipped, *at["create_personas_sales_rep_user"]), step)
        # The scripts first: the org refuses a rule on a value that no script in it has yet.
        (shared,), (qb,), (mfg,) = (at[f"deploy_post_{b}guidedselling"] for b in ("", "qb_", "manufacturing_"))
        self.assertLess(shared, min(qb, mfg), "both embed its integration script")
        self.assertLess(max(qb, mfg), shipped)
        given = {}
        for i, (task, options, _) in enumerate(steps):
            own = (self.cci["tasks"].get(task) or {}).get("options") or {}
            if {**own, **options}.get("user_alias") == "salesrep":
                for name in ac._step_assigns(task, {**own, **options}, self.cci["tasks"], self.sets, task)[1]:
                    given.setdefault(name, []).append(i)
        self.assertEqual({n: given.get(n) for n in ("OmniStudioExecution", "RLM_Guided_Selling_Seller")},
                         {"OmniStudioExecution": [step], "RLM_Guided_Selling_Seller": [step]})
        self.assertEqual({"OmniStudioAdmin", "RLM_Guided_Selling", "RLM_MFG_Guided_Selling"} & set(given), set())

        def runs(index, flags):
            return ac.evaluate_when(steps[index][2], {**self.cci["project"]["custom"], **flags}, ORG) is True
        load = [i for i, (task, _, _) in enumerate(steps) if task == "insert_qb_guidedselling_products_data"]
        self.assertEqual(len(load), 1)
        names = ["guidedselling", "mfg_guidedselling", "personas", "qb"]
        self.assertEqual(sorted(set(re.findall(r"project__custom__(\w+)", steps[step][2]))), names)
        for values in itertools.product((False, True), repeat=len(names)):
            flags = dict(zip(names, values))
            if flags["mfg_guidedselling"] and not flags["guidedselling"]:
                continue  # the flag check stops that build
            self.assertEqual(runs(qb, flags), flags["guidedselling"] and flags["qb"], flags)
            self.assertEqual(runs(qb, flags), runs(load[0], flags), "the scripts and the products they find")
            # With no script the org refuses the sharing rules, and a seller has nothing to be given.
            self.assertEqual(runs(shipped, flags), runs(qb, flags) or runs(mfg, flags), flags)
            self.assertEqual(runs(step, flags), runs(shipped, flags) and flags["personas"], flags)
            if runs(shipped, flags):
                self.assertTrue(runs(shared, flags), flags)

    def test_the_build_support_bundle_deploys_on_every_build_and_post_utils_once(self):
        where = [(f, n, s.get("when")) for f, flow in self.cci["flows"].items()
                 for n, s in (flow.get("steps") or {}).items()
                 if isinstance(s, dict) and s.get("task") in ("deploy_post_build_support", "deploy_post_utils")]
        self.assertEqual(where, [("prepare_utils", 1, None),
                                 ("prepare_utils", 2, "project_config.project__custom__utils")])
        callers = [f for f, flow in self.cci["flows"].items() for s in (flow.get("steps") or {}).values()
                   if isinstance(s, dict) and s.get("flow") == "prepare_utils"]
        self.assertEqual(callers, ["prepare_quantumbit"])

    def test_each_user_gets_the_post_utils_sets_in_one_step(self):
        """One step for the running user, with every set the bundle ships, and one for the sales rep
        persona, with the four it may have. Each runs after the bundle deploys, and only when it does."""
        ships = {p.name.split(".")[0] for p in (REPO / "unpackaged" / "post_utils" / "permissionsets").iterdir()}
        steps = list(self._build_steps())
        at = {name: next(i for i, (task, _, _) in enumerate(steps) if task == name)
              for name in ("deploy_post_utils", "create_personas_sales_rep_user")}
        found = {}
        for i, (task, options, when) in enumerate(steps):
            if task != "assign_permission_sets":
                continue
            names = ac._step_assigns(task, options, self.cci["tasks"], self.sets, task)[1]
            if ships & set(names):
                self.assertEqual(len(names), len(set(names)))
                found.setdefault(options.get("user_alias") or ac.RUNNING_USER, []).append((i, set(names), when))
        self.assertEqual({who: len(v) for who, v in found.items()}, {ac.RUNNING_USER: 1, "salesrep": 1})
        i, names, when = found[ac.RUNNING_USER][0]
        self.assertEqual((names, when), (ships, "project_config.project__custom__utils"))
        self.assertLess(at["deploy_post_utils"], i)
        i, names, when = found["salesrep"][0]
        self.assertEqual(names, {"RLM_DecisionTableManager", "RLM_RenewalQuotes", "RLM_UsageDatatables",
                                 "RLM_UsageUploader"})
        self.assertEqual(when, "project_config.project__custom__personas and project_config.project__custom__utils")
        self.assertLess(max(at.values()), i)

    def test_a_recalculated_group_set_is_also_assigned(self):
        recalculated = {s["options"]["access_set"] for _, s in self._steps()
                        if s["task"] == "recalculate_permission_set_groups"}
        assigned = {s["options"]["access_set"] for _, s in self._steps() if s["task"] == "assign_org_access"}
        self.assertLessEqual(recalculated, assigned)


class _Response:
    def __init__(self, body, ok=True, status=200):
        self._body, self.ok, self.status_code, self.text = body, ok, status, json.dumps(body)

    def json(self):
        return self._body


class AssignTaskRunTest(unittest.TestCase):
    """AssignOrgAccess._run_task against a faked org: what it queries, inserts, reads back and refuses."""

    def setUp(self):
        import logging
        import tempfile
        from types import SimpleNamespace
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / "config").mkdir()
        (root / "config" / "access_catalog.yml").write_text(yaml.safe_dump(SETS_FILE))
        self.task = object.__new__(assign_task.AssignOrgAccess)
        self.task.options = {"access_set": "core"}
        self.task.project_config = SimpleNamespace(repo_root=str(root))
        self.task.logger = logging.getLogger("test_assign")
        self.org = {"CoreLic": "L1", "TemplateLic": "L2"}   # licenses on the org
        self.held = set()                                    # (user id, license id)
        self.users = [{"Id": "U2", "Alias": "rep"}]
        self.answers = None                                  # per-row insert answers; None accepts every row
        self.posts = []
        self.persist = True
        self.task._running_user_id = lambda: "U1"
        self.task._api_base = lambda: ("https://x", "https://x/services/data/v1")
        self.task._query = self._query
        self.task._request = self._request

    def _query(self, soql):
        if "FROM PermissionSetLicenseAssign" in soql:
            return [{"AssigneeId": u, "PermissionSetLicenseId": i} for u, i in sorted(self.held)
                    if f"'{u}'" in soql and f"'{i}'" in soql]
        if "FROM PermissionSetLicense" in soql:
            return [{"Id": i, "DeveloperName": n} for n, i in self.org.items() if f"'{n}'" in soql]
        if "FROM User" in soql:
            return [u for u in self.users if f"'{u['Alias']}'" in soql]
        raise AssertionError(soql)

    def _request(self, method, url, json=None, **_):
        self.assertEqual((method, url), ("POST", "https://x/services/data/v1/composite/sobjects"))
        self.assertIs(json["allOrNone"], False)
        self.posts.append(json["records"])
        answers = self.answers or [{"success": True, "errors": []}] * len(json["records"])
        for record, answer in zip(json["records"], answers):
            self.assertEqual(record["attributes"], {"type": "PermissionSetLicenseAssign"})
            if isinstance(answer, dict) and answer.get("success") is True and self.persist:
                self.held.add((record["AssigneeId"], record["PermissionSetLicenseId"]))
        return _Response(answers)

    def test_assigns_what_is_not_held_and_reports_it(self):
        self.held = {("U1", "L1")}
        self.task._run_task()
        self.assertEqual([[(r["AssigneeId"], r["PermissionSetLicenseId"]) for r in p] for p in self.posts],
                         [[("U1", "L2")]])
        self.assertEqual(self.task.return_values["assigned"], ["TemplateLic"])
        self.assertEqual(self.task.return_values["already_held"], ["CoreLic"])

    def test_a_when_available_name_the_org_lacks_is_skipped(self):
        del self.org["TemplateLic"]
        self.task._run_task()
        self.assertEqual(self.task.return_values["skipped_absent"], ["TemplateLic"])
        self.assertEqual(self.task.return_values["assigned"], ["CoreLic"])

    def test_a_required_name_the_org_lacks_fails_before_any_write(self):
        del self.org["CoreLic"]
        with self.assertRaisesRegex(Exception, "does not have license CoreLic. Nothing was assigned"):
            self.task._run_task()
        self.assertEqual(self.posts, [])

    def test_nothing_to_assign_sends_nothing(self):
        self.held = {("U1", "L1"), ("U1", "L2")}
        self.task._run_task()
        self.assertEqual(self.posts, [])

    def test_a_refusal_fails_unless_tolerant(self):
        refused = [{"success": False, "errors": [{"statusCode": "FIELD_INTEGRITY_EXCEPTION", "message": "no"}]},
                   {"success": True, "errors": []}]
        self.answers = refused
        with self.assertRaisesRegex(Exception, r"refused 1 assignment\(s\): CoreLic"):
            self.task._run_task()
        self.held.clear()
        self.task.options["tolerant"] = "true"
        self.task._run_task()
        self.assertEqual(self.task.return_values["refused"], ["CoreLic"])
        self.assertEqual(self.task.return_values["assigned"], ["TemplateLic"])

    def test_no_free_seat_skips_a_when_available_license_and_fails_a_required_one(self):
        limit = {"success": False, "errors": [{"statusCode": "LICENSE_LIMIT_EXCEEDED", "message": "none"}]}
        self.held = {("U1", "L1")}
        self.answers = [limit]
        with self.assertLogs("test_assign", "WARNING") as logged:
            self.task._run_task()
        self.assertEqual(self.task.return_values["skipped_no_seat"], ["TemplateLic"])
        self.assertIn("no free seat (when available): TemplateLic: LICENSE_LIMIT_EXCEEDED: none", logged.output[0])
        self.held = {("U1", "L2")}
        with self.assertRaisesRegex(Exception, "refused 1 assignment"):
            self.task._run_task()

    def test_a_failed_batch_stops_the_sending_and_earlier_batches_are_still_read_back_and_reported(self):
        from unittest import mock
        self.org["ThirdLic"] = "L3"
        sets = dict(SETS_FILE, sets={"core": {"kind": "license", "names": ["CoreLic", "TemplateLic", "ThirdLic"]}})
        (Path(self.tmp.name) / "config" / "access_catalog.yml").write_text(yaml.safe_dump(sets))
        accept = self._request

        def second_batch_fails(method, url, json=None, **kw):
            if self.posts:
                self.posts.append(json["records"])
                return _Response({"message": "down"}, ok=False, status=503)
            return accept(method, url, json=json, **kw)

        self.task._request = second_batch_fails
        with mock.patch.object(assign_task, "BATCH", 1):
            with self.assertRaisesRegex(Exception, r"rows 2-2 of 3 failed \(503\).*1 assignment\(s\) from earlier"):
                self.task._run_task()
        self.assertEqual(len(self.posts), 2)                       # the failed batch is not resent, the third never sent
        self.assertEqual(len(self.task.return_values["assigned"]), 1)
        self.assertEqual(len(self.held), 1)

    def test_an_answer_whose_rows_are_not_results_stops_the_task_without_a_crash(self):
        for bad in ([None, None], [{"success": "yes"}, {"success": True}],
                    [{"success": False, "errors": ["x"]}, {"success": True}], [{"success": True}]):
            self.answers, self.posts, self.held, self.persist = bad, [], set(), False
            with self.subTest(bad=bad), self.assertRaisesRegex(Exception, "unexpected answer"):
                self.task._run_task()
            self.assertEqual(self.task.return_values["assigned"], [])

    def test_an_error_code_of_any_shape_sorts_as_a_refusal_and_never_raises(self):
        rows = [{"name": "CoreLic", "user": "u"}] * 3
        results = [{"success": False, "errors": [{"statusCode": []}]},
                   {"success": False, "errors": [{"statusCode": {"a": 1}, "message": None}]},
                   {"success": False, "errors": [{}]}]
        inserted, no_seat, refused = assign_task.sort_results(rows, results, "license", {"license": {}})
        self.assertEqual((inserted, no_seat, len(refused)), ([], [], 3))
        self.assertIn("[]", refused[0]["error"])

    def test_well_formed_accepts_the_shapes_the_org_returns(self):
        ok = [{"success": True, "errors": []}, {"success": False, "errors": [{"statusCode": "X", "message": "m"}]},
              {"id": "1", "success": True}]
        self.assertTrue(assign_task.well_formed(ok, 3))
        self.assertTrue(assign_task.well_formed([], 0))
        self.assertFalse(assign_task.well_formed(ok, 2))
        self.assertFalse(assign_task.well_formed({"errors": []}, 1))

    def test_an_insert_that_gets_no_answer_or_a_server_error_is_reported_as_in_doubt_and_not_resent(self):
        def no_answer(method, url, json=None, **_):
            self.posts.append(json["records"])
            raise ConnectionError("reset")

        def server_error(method, url, json=None, **_):
            self.posts.append(json["records"])
            return _Response({"message": "gateway"}, ok=False, status=504)

        for request, text in ((no_answer, "got no answer"), (server_error, r"failed \(504\), so it may or may not")):
            self.posts, self.task._request = [], request
            with self.subTest(text=text), self.assertRaisesRegex(Exception, text):
                self.task._run_task()
            self.assertEqual(len(self.posts), 1)

    def test_an_accepted_insert_the_read_back_does_not_show_fails_even_when_tolerant(self):
        self.persist = False
        self.task.options["tolerant"] = True
        with self.assertRaisesRegex(Exception, "read-back does not show them: CoreLic, TemplateLic"):
            self.task._run_task()

    def test_user_alias_assigns_to_those_users_and_an_unknown_alias_is_refused(self):
        self.task.options["user_alias"] = "rep"
        self.task._run_task()
        self.assertEqual({r["AssigneeId"] for r in self.posts[0]}, {"U2"})
        self.task.options["user_alias"] = "rep, ghost"
        with self.assertRaisesRegex(Exception, "No active user has the alias ghost"):
            self.task._run_task()

    def test_an_unknown_set_and_a_short_answer_are_refused(self):
        self.task.options["access_set"] = "nope"
        with self.assertRaisesRegex(Exception, "is not in config/access_catalog.yml. Sets: core, groups"):
            self.task._run_task()
        self.task.options["access_set"] = "core"
        self.answers = [{"success": True, "errors": []}]   # two rows sent, one answer
        with self.assertRaisesRegex(Exception, "unexpected answer"):
            self.task._run_task()

    def test_a_failed_request_says_how_many_rows_went_first(self):
        self.task._request = lambda *a, **k: _Response({"message": "down"}, ok=False, status=503)
        with self.assertRaisesRegex(Exception, r"rows 1-2 of 2 failed \(503\)"):
            self.task._run_task()


class RepoPathTest(unittest.TestCase):
    """A path option must stay inside the repository, also when the repository is a folder of links."""

    def test_a_linked_folder_is_inside_and_a_path_that_climbs_out_is_refused(self):
        import os
        import tempfile
        from tasks.rlm_access_report import repo_path
        with tempfile.TemporaryDirectory() as tmp:
            real, work = Path(tmp) / "real", Path(tmp) / "work"
            (real / "config").mkdir(parents=True)
            (real / "config" / "access_catalog.yml").write_text("version: 1\n")
            work.mkdir()
            os.symlink(real / "config", work / "config", target_is_directory=True)   # as a harness workspace does
            got = repo_path(str(work), "config/access_catalog.yml", "catalog")
            self.assertEqual(got.read_text(), "version: 1\n")
            for bad in ("../real/config/access_catalog.yml", "config/../../x.yml", "/etc/hosts"):
                with self.subTest(bad=bad), self.assertRaises(Exception):
                    repo_path(str(work), bad, "catalog")

    def test_a_baseline_is_not_written_through_a_link(self):
        import os
        import tempfile
        from tasks.rlm_access_report import ReportOrgAccess
        task = ReportOrgAccess.__new__(ReportOrgAccess)
        with tempfile.TemporaryDirectory() as tmp:
            repo, work = Path(tmp) / "repo", Path(tmp) / "work"
            (repo / "config" / "access_baselines").mkdir(parents=True)
            (repo / "config" / "elsewhere").mkdir()
            (repo / "config" / "access_catalog.yml").write_text("version: 1\n")
            os.symlink(repo / "config" / "access_catalog.yml", repo / "config" / "access_baselines" / "ent.json")
            work.mkdir()
            os.symlink(repo / "config", work / "config", target_is_directory=True)   # a build workspace
            for root in (repo, work):
                with self.subTest(root=root.name):
                    ok = task._repo_path(str(root), "config/access_baselines/new.json", "write_baseline")
                    self.assertEqual(ok.name, "new.json")
                    with self.assertRaisesRegex(Exception, "not a link"):
                        task._repo_path(str(root), "config/access_baselines/ent.json", "write_baseline")
            os.unlink(repo / "config" / "access_baselines" / "ent.json")
            os.rmdir(repo / "config" / "access_baselines")
            os.symlink(repo / "config" / "elsewhere", repo / "config" / "access_baselines", target_is_directory=True)
            with self.assertRaisesRegex(Exception, "not a link"):   # the folder itself a link
                task._repo_path(str(repo), "config/access_baselines/new.json", "write_baseline")

    def test_a_link_below_a_top_level_entry_that_leads_out_is_refused(self):
        import os
        import tempfile
        from tasks.rlm_access_report import repo_path
        with tempfile.TemporaryDirectory() as tmp:
            repo, outside = Path(tmp) / "repo", Path(tmp) / "outside"
            (repo / "config").mkdir(parents=True)
            outside.mkdir()
            (outside / "secret.yml").write_text("x\n")
            os.symlink(outside, repo / "config" / "access_baselines", target_is_directory=True)
            os.symlink(outside / "secret.yml", repo / "config" / "access_catalog.yml")
            (repo / "config" / "real.yml").write_text("ok\n")
            self.assertEqual(repo_path(str(repo), "config/real.yml", "catalog").read_text(), "ok\n")
            repo_path(str(repo), "config/not_yet_written.json", "write_baseline")   # a file to be created
            for bad in ("config/access_baselines/ent.json", "config/access_catalog.yml"):
                with self.subTest(bad=bad), self.assertRaises(Exception):
                    repo_path(str(repo), bad, "catalog")


class RecalculateAccessSetTest(unittest.TestCase):
    """recalculate_permission_set_groups -o access_set: names from a group set of the catalog."""

    def setUp(self):
        import logging
        from types import SimpleNamespace
        self.task = object.__new__(recalc_task.RecalculatePermissionSetGroups)
        self.task.project_config = SimpleNamespace(repo_root=str(REPO))
        self.task.logger = logging.getLogger("test_recalc")

    def test_names_come_from_the_set_with_the_optional_ones_marked(self):
        self.task.options = {"access_set": "unified_catalog_groups"}
        self.assertEqual(self.task._requested_groups()[1], {"UnifiedCatalogAdminPsl", "UnifiedCatalogDesignerPsl"})
        self.task.options = {"access_set": "core_groups"}
        names, optional = self.task._requested_groups()
        self.assertEqual((len(names), optional), (11, set()))
        self.task.options = {"api_names": "A, B"}
        self.assertEqual(self.task._requested_groups(), (["A", "B"], set()))

    def test_both_options_a_license_set_and_an_unknown_set_are_refused(self):
        for options in ({"access_set": "core_groups", "api_names": "A"}, {"access_set": "core_licenses"},
                        {"access_set": "nope"}, {}):
            self.task.options = options
            with self.subTest(options=options), self.assertRaises(Exception):
                self.task._requested_groups()

    def test_a_set_naming_a_packaged_group_is_refused_by_name(self):
        from unittest import mock
        fake = ({"license": {}, "permission_set": {}, "group": {"pkg__GroupA": {"tier": "required"}}},
                {"packaged": {"kind": "group", "names": ["Local", "pkg__GroupA"]}})
        self.task.options = {"access_set": "packaged"}
        with mock.patch.object(recalc_task, "read_catalog", return_value=fake):
            with self.assertRaisesRegex(Exception, "pkg__GroupA"):
                self.task._requested_groups()

    def test_an_absent_when_available_group_is_left_out_and_nothing_is_recalculated(self):
        from unittest import mock
        fake = ({"license": {}, "permission_set": {}, "group": {"Maybe": {"tier": "when_available"}}},
                {"optional": {"kind": "group", "names": ["Maybe"]}})
        self.task.options = {"access_set": "optional"}
        asked = []
        self.task._query_groups = lambda names: asked.append(list(names)) or []
        with mock.patch.object(recalc_task, "read_catalog", return_value=fake):
            self.task._run_task()
        self.assertEqual(asked, [["Maybe"]])

    def test_a_group_this_repository_deploys_is_never_when_available(self):
        from tasks.rlm_access_report import read_catalog
        catalog, sets = read_catalog(REPO / "config" / "access_catalog.yml")
        deployed = {p.name.split(".")[0] for folder in ("force-app", "unpackaged", "templates")
                    for p in (REPO / folder).rglob("*.permissionsetgroup-meta.xml")}
        self.assertIn("RLM_PSL", deployed)
        self.assertNotIn("RLM_TSO", deployed)   # its members are assigned directly: set tso_member_permission_sets
        members = sets["tso_member_permission_sets"]["names"]
        self.assertEqual(len(members), 50)
        # Each must stay when_available: a required one fails the step, before anything is
        # assigned, on every org that lacks it.
        self.assertEqual([n for n in members if catalog["permission_set"].get(n, {}).get("tier") != "when_available"], [])
        optional = {n for n, entry in catalog["group"].items() if entry.get("tier") == "when_available"}
        self.assertEqual(deployed & optional, set())   # a group the repo deploys must be found by its steps

    def test_a_set_assigned_on_every_build_names_only_when_available_items(self):
        import yaml
        from tasks.rlm_access_report import read_catalog
        catalog, sets = read_catalog(REPO / "config" / "access_catalog.yml")
        every_build = ("tso_licenses", "tso_member_permission_sets", "template_permission_sets",
                       "unified_catalog_groups")
        flows = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))["flows"]
        steps = [step for flow in flows.values() for step in (flow.get("steps") or {}).values()
                 if (step.get("options") or {}).get("access_set") in every_build]
        self.assertEqual(sorted(s["options"]["access_set"] for s in steps), sorted(every_build))
        for step in steps:
            name = step["options"]["access_set"]
            with self.subTest(access_set=name):
                self.assertNotIn("when", step)   # no flag: it runs on every build
                tiers = catalog[sets[name]["kind"]]
                # A required name fails its step, before anything is assigned, on an org that lacks it.
                self.assertEqual([n for n in sets[name]["names"]
                                  if tiers.get(n, {}).get("tier") != "when_available"], [])


if __name__ == "__main__":
    unittest.main()
