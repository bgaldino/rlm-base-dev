"""config/flag_rules.yml: the check works, the shipped flag sets pass, and the rules match the repository.

    python tests/test_flag_rules.py

The last class scans what each flag set deploys for a name nothing in that set ships. It shows that a
rule is still needed, and that no rule is missing. No org needed. The scan reads names only, so it cannot
see a Setup page, a license, a record a data plan needs or what Apex does at run time.
"""
import collections
import csv
import json
import random
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.ux import _flags as ux  # noqa: E402
from tasks import access_catalog as ac  # noqa: E402
from tasks import flag_rules as fr  # noqa: E402

CCI = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
CUSTOM = CCI["project"]["custom"]
FLAGS = sorted(name for name, value in CUSTOM.items() if isinstance(value, bool))
RULES = {rule["id"]: rule for rule in fr.load_rules()}
ERRORS = {name for name, rule in RULES.items() if rule["severity"] == "error"}
SCENARIOS = json.loads((REPO / "scripts/build_harness/scenarios.json").read_text(encoding="utf-8"))["scenarios"]
ORG = {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"}


def ids(rules):
    return [rule["id"] for rule in rules]


def broken(rule):
    """The default flags changed only as far as the rule needs to be broken."""
    wrong = {name: not value for name, value in rule["needs"].items() if name not in rule["when"]}
    return {**CUSTOM, **wrong, **rule["when"]}


class Check(unittest.TestCase):
    def test_every_rule_fires_when_broken_and_only_then(self):
        for name, rule in RULES.items():
            with self.subTest(name):
                result = fr.check(broken(rule))
                self.assertIn(name, ids(result.errors if rule["severity"] == "error" else result.warnings))
                self.assertEqual(result.failed, bool(result.errors))
                for needed, value in rule["needs"].items():
                    if needed not in rule["when"]:
                        met = fr.check({**broken(rule), **rule["needs"]})
                        self.assertNotIn(name, ids(met.errors + met.warnings))

    def test_each_need_counts_on_its_own(self):
        flags = {**CUSTOM, "prm_exp_bundle": True, "prm": True, "tso": False}
        self.assertEqual(ids(fr.check(flags).warnings), ["prm-site-needs-prm-tso"])

    def test_the_default_flags_break_no_rule(self):
        self.assertEqual(fr.report(fr.check(CUSTOM)), "")

    def test_every_shipped_scenario_and_profile_breaks_only_the_expected_rule(self):
        self.assertGreaterEqual({s["scenario_id"] for s in SCENARIOS},
                                {"dev-lightweight", "ent-lightweight", "ent-no-brand", "ent-baseline", "cdo-template",
                                 "pde", "pde-dev-r1", "ent-badger"})
        for scenario in SCENARIOS:
            with self.subTest(scenario["scenario_id"]):
                self.assertLessEqual(set(scenario["flag_overrides"]), set(CUSTOM))
                found = fr.check({**CUSTOM, **scenario["flag_overrides"]})
                light = scenario["scenario_id"] in {"dev-lightweight", "ent-lightweight"}  # rating without analytics
                self.assertEqual((ids(found.errors), ids(found.warnings)), ([], ["rating-needs-analytics"] * light))

    def test_a_flag_reads_as_a_step_condition_reads_it(self):
        """By truth value, and a flag that is not set is off."""
        self.assertEqual(ids(fr.check({"billing": True, "qb": True}).errors), ["billing-needs-tax"])
        self.assertEqual(ids(fr.check({"billing": 1, "qb": 1, "tax": 1}).errors), [])

    def test_q3_needs_qb_and_adds_to_it_without_a_warning(self):
        without = {**CUSTOM, "q3": True, "qb": False}
        self.assertEqual(ids(fr.check(without).errors), ["billing-needs-data", "sample-data-needs-data", "q3-needs-qb"])
        off = {"billing": False, "billing_ui": False, "ux": False, "sample_data": False}
        self.assertEqual(ids(fr.check({**without, **off}).errors), ["q3-needs-qb"])
        self.assertEqual(fr.report(fr.check({**CUSTOM, "q3": True, "qb": True})), "")

    def test_the_manufacturing_data_does_what_the_qb_data_does_for_a_build(self):
        """Alone, beside qb and under either brand it breaks no rule, and q3 still needs qb."""
        mfg = {**CUSTOM, "mfg": True, "mfg_core": True, "index_and_search": True}
        for qb in (False, True):
            for badger in (False, True):
                with self.subTest(qb=qb, badger=badger):
                    self.assertEqual(fr.report(fr.check({**mfg, "qb": qb, "badger": badger, "quantumbit": not badger})), "")
        self.assertEqual(ids(fr.check({**mfg, "qb": False, "q3": True}).errors), ["q3-needs-qb"])
        self.assertEqual(ids(fr.check({**mfg, "mfg_core": False}).errors), ["mfg-needs-mfg-core"])
        self.assertEqual(fr.report(fr.check({**mfg, "mfg_core": False, "dro": False})), "")

    def test_constraint_models_without_the_bundle_give_one_warning_and_no_models_give_none(self):
        for qb, mfg, wanted in ((True, False, ["constraint-models-without-engine"]),
                                (True, True, ["constraint-models-without-engine"]),
                                (False, True, ["mfg-constraint-models-without-engine"]),
                                (False, False, [])):
            for data in (True, False):
                with self.subTest(qb=qb, mfg=mfg, constraints_data=data):
                    flags = {**CUSTOM, "constraints": False, "constraints_data": data, "qb": qb, "mfg": mfg}
                    found = [name for name in ids(fr.check(flags).warnings) if "constraint-models" in name]
                    self.assertEqual(found, wanted if data else [])

    def test_account_forecasting_needs_the_manufacturing_core_and_data(self):
        aaf = {**CUSTOM, "mfg": True, "mfg_core": True, "mfg_aaf": True, "dro": False}
        self.assertEqual(fr.report(fr.check(aaf)), "")
        for flag in ("mfg", "mfg_core"):
            with self.subTest(flag):
                self.assertEqual(ids(fr.check({**aaf, flag: False}).errors), ["mfg-aaf-needs-mfg"])

    def test_product_search_without_product_data_gives_a_warning(self):
        flags = {**CUSTOM, "qb": False, "mfg": False, "index_and_search": True}
        self.assertIn("search-needs-data", ids(fr.check(flags).warnings))


class Allow(unittest.TestCase):
    FLAGS = {**CUSTOM, "billing": True, "tax": False, "qb": False, "sample_data": False}

    def test_it_allows_the_named_rule_and_no_other(self):
        self.assertEqual(ids(fr.check(self.FLAGS).errors), ["billing-needs-tax", "billing-needs-data"])
        result = fr.check({**self.FLAGS, "flag_rules_allow": " billing-needs-tax ,"})
        self.assertEqual((ids(result.allowed), ids(result.errors)), (["billing-needs-tax"], ["billing-needs-data"]))
        self.assertTrue(result.failed)
        both = fr.check({**self.FLAGS, "flag_rules_allow": "billing-needs-tax,billing-needs-data"})
        self.assertFalse(both.failed)
        self.assertEqual(fr.report(both).count("ALLOWED "), 2, "an allowed rule is still printed")

    def test_an_id_that_is_not_an_error_rule_fails_even_when_the_flags_are_fine(self):
        for name in ("billing-needs-taxes", "all", "*", "clm-data-needs-clm"):
            with self.subTest(name):
                result = fr.check({**CUSTOM, "flag_rules_allow": name})
                self.assertTrue(result.failed)
                self.assertIn(f"names {name},", fr.report(result))

    def test_the_option_replaces_the_key(self):
        flags = {**self.FLAGS, "flag_rules_allow": "billing-needs-tax"}
        self.assertEqual(ids(fr.check(flags, "billing-needs-data").allowed), ["billing-needs-data"])
        self.assertEqual(ids(fr.check(flags, "").allowed), [])

    def test_a_value_that_is_not_a_list_of_names_is_refused(self):
        self.assertEqual(fr.parse_allow(["a", " b "]), ["a", "b"])
        for value in (True, 3, {"a": 1}, [1]):
            with self.subTest(value):
                self.assertRaises(fr.FlagRulesError, fr.parse_allow, value)
                result = fr.check({**CUSTOM, "flag_rules_allow": value})
                self.assertTrue(result.failed)
                self.assertIn("must be a comma-separated list", fr.report(result))

    def test_the_hint_names_everything_the_build_needs_allowed(self):
        text = fr.report(fr.check({**self.FLAGS, "flag_rules_allow": "billing-needs-tax"}))
        self.assertIn('flag_rules_allow: "billing-needs-tax,billing-needs-data"', text)
        self.assertNotIn("To build this anyway", fr.report(fr.check({**CUSTOM, "flag_rules_allow": "nope"})))


class RulesFile(unittest.TestCase):
    def test_every_flag_and_step_a_rule_names_exists(self):
        for name, rule in RULES.items():
            with self.subTest(name):
                self.assertLessEqual({*rule["when"], *rule["needs"]}, set(FLAGS))
                flow, task = rule["fails_at"].split("/")
                self.assertIn(task, [step.get("task") for step in CCI["flows"][flow]["steps"].values()])
        self.assertEqual(CUSTOM["flag_rules_allow"], "")

    def test_a_malformed_file_is_refused(self):
        good = dict(RULES["billing-needs-tax"])
        cases = {"no version": {"rules": [good]}, "twice": {"version": 1, "rules": [good, good]}}
        for key, value in (("severity", "info"), ("basis", "guess"), ("when", {}), ("needs", {"tax": "yes"}),
                           ("message", " "), ("extra", 1)):
            cases[key] = {"version": 1, "rules": [{**good, key: value}]}
        for label, data in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "rules.yml"
                path.write_text(yaml.safe_dump(data), encoding="utf-8")
                self.assertRaises(fr.FlagRulesError, fr.load_rules, path)
        self.assertRaises(fr.FlagRulesError, fr.load_rules, REPO / "config" / "no_such_file.yml")


class Wiring(unittest.TestCase):
    def test_the_check_is_the_first_task_of_a_build(self):
        self.assertEqual(next(iter(steps()))[:2], ("check_flag_rules", None))

    def test_q3_data_loads_after_the_qb_data_and_never_without_it(self):
        after = {  # each q3 load and the qb load it builds on
            "insert_q3_pcm_data": "insert_quantumbit_pcm_data",
            "insert_q3_pricing_data": "insert_quantumbit_pricing_data",
            "insert_q3_dro_data_scratch": "insert_qb_dro_data",
            "insert_q3_dro_data_prod": "insert_qb_dro_data",
            "insert_q3_billing_data": "insert_billing_data",
            "insert_q3_tax_data": "insert_tax_data",
            "insert_q3_rating_data": "insert_qb_rating_entitlements_data",
            "insert_q3_rating_entitlements_data": "insert_q3_rating_data",
            "insert_q3_rates_data": "insert_qb_rates_data",
        }
        self.assertEqual(set(after), {name for name in CCI["tasks"] if name.startswith("insert_q3_")})
        for scratch, absent in ((True, "insert_q3_dro_data_prod"), (False, "insert_q3_dro_data_scratch")):
            def build(**flags):
                return [task for task, when, _ in steps()
                        if ac.evaluate_when(when, {**CUSTOM, **flags}, {**ORG, "scratch": scratch}) is True]
            with self.subTest(scratch=scratch):
                qb, both = build(), build(q3=True)
                q3 = set(after) - {absent}
                self.assertEqual([task for task in both if task not in q3], qb, "q3 only adds steps")
                self.assertEqual(sorted(task for task in both if task in q3), sorted(q3), "each once")
                for task in q3:
                    self.assertLess(both.index(after[task]), both.index(task), task)
                loads = set(after) | set(after.values()) | {"create_sequence_policies"}
                self.assertFalse(loads & set(build(q3=True, qb=False)))
                held = {"insert_tax_data", "insert_billing_data", "create_sequence_policies"}
                self.assertLessEqual(held, set(qb))
                self.assertFalse(held & set(build(q3=True, refresh=True)), "not on a refresh")
                for flag in set(FLAGS) - {"q3"}:
                    ran = set(build(**{"q3": True, flag: not CUSTOM[flag]}))
                    for task in q3:
                        due = after[task] in ran and (task != "insert_q3_billing_data" or "insert_q3_tax_data" in ran)
                        self.assertEqual(task in ran, due, f"{task} with {flag} flipped")

    def test_manufacturing_data_loads_last_in_every_slot_and_changes_no_other_build(self):
        """Each load comes after qb's and q3's and before what reads or activates the records."""
        slots = {  # the load, the qb and q3 loads before it, and the steps that must come after it
            "insert_mfg_pcm_data": (["insert_quantumbit_pcm_data", "insert_q3_pcm_data"], ["insert_mfg_pricing_data"]),
            "insert_mfg_pricing_data": (["insert_quantumbit_pricing_data", "insert_q3_pricing_data"],
                                        ["insert_mfg_tax_data", "insert_mfg_billing_data", "insert_scratch_data"]),
            "insert_mfg_tax_data": (["insert_tax_data", "insert_q3_tax_data"], ["activate_tax_records"]),
            "insert_mfg_billing_data": (
                ["deploy_post_billing", "insert_billing_data", "insert_q3_billing_data"],
                ["activate_default_payment_term", "activate_billing_records", "deploy_billing_id_settings",
                 "activate_ledger_rule_filters"]),
            "insert_mfg_dro_data": (["insert_qb_dro_data", "insert_q3_dro_data_scratch", "deploy_post_manufacturing_flows"],
                                    ["update_product_fulfillment_decomp_rules"]),
        }
        own = {*slots, "deploy_post_mfg_images", "apply_context_mfg"}
        rebates = {"insert_mfg_rebates_data"}  # on its own flag: the next test but one
        plans = {name for name, task in CCI["tasks"].items()
                 if "/mfg/" in str((task.get("options") or {}).get("pathtoexportjson")) and name.startswith("insert_")}
        guided = {"insert_mfg_guidedselling_products_data"}  # on its own flag too
        self.assertEqual(plans, {*slots, *rebates, *guided, "insert_mfg_aaf_data"})
        for load in plans:  # insert_mfg_pcm_data loads mfg-pcm
            options = CCI["tasks"][load]["options"]
            self.assertEqual(Path(options["pathtoexportjson"]).name, load[7:-5].replace("_", "-"))
        self.assertIs(CCI["tasks"]["insert_mfg_dro_data"]["options"]["dynamic_assigned_to_user"], True)
        catalog, policies, decomposition = ("configure_product_discovery_settings", "create_sequence_policies",
                                            "update_product_fulfillment_decomp_rules")
        # The constraint model steps run tasks that other steps run too, so their options tell them apart.
        models = ["validate_cml", "import_cml", "import_cml", "manage_expression_sets", "manage_expression_sets"]

        def for_mfg_models(options):
            return any(name in str(options) for name in ("datasets/constraints/mfg/", "RLM_MFG_GeneratorSet_V1", "RLM_MFG_Fuel_Cell_V1"))

        def build(**flags):
            return [(task, options) for task, when, options in steps()
                    if runs(when, {**CUSTOM, "mfg_core": True, **flags})]

        def names(ran):
            return [task for task, _ in ran]

        for qb in (False, True):
            for badger in (False, True):
                brand = {"qb": qb, "q3": qb, "badger": badger, "quantumbit": not badger}
                with self.subTest(**brand):
                    ran = build(mfg=True, **brand)
                    self.assertEqual([task for task, options in ran if for_mfg_models(options)], models)
                    order = names(ran)
                    self.assertEqual(sorted(t for t in order if t in own), sorted(own), "each once")
                    for load, (before, after) in slots.items():
                        for task in before if qb else [t for t in before if t.startswith("deploy_")]:
                            self.assertLess(order.index(task), order.index(load), f"{task} before {load}")
                        for task in after:
                            last = len(order) - 1 - order[::-1].index(task)
                            self.assertGreater(last, order.index(load), f"{task} after {load}")
                    self.assertGreater(order.index("rebuild_search_index"), order.index("insert_mfg_pricing_data"))
                    self.assertEqual([options.get("default_catalog") for task, options in ran if task == catalog],
                                     ["Badger Equipment" if badger or not qb else "QuantumBit Software"])
                    # Beside qb the data only adds steps, apart from the brand's choice of the default catalog.
                    if qb:
                        added = own | {catalog, policies, decomposition}
                        without = names(build(mfg=False, **brand))
                        self.assertEqual([t for t, options in ran if t not in added and not for_mfg_models(options)],
                                         [t for t in without if t not in added])
                        for task in (policies, decomposition):
                            self.assertEqual(order.count(task), without.count(task) + 1, task)
        # With mfg off, no other flag turns a manufacturing data step on.
        for name in [None, *(f for f in FLAGS if f != "mfg")]:
            flags = {name: not CUSTOM[name]} if name else {}
            ran = build(mfg=False, **{"mfg_core": True, **flags})
            self.assertFalse(own & set(names(ran)), name)
            self.assertNotIn("Badger Equipment", [options.get("default_catalog") for _, options in ran])
            self.assertFalse([task for task, options in ran if for_mfg_models(options)], name)
        self.assertFalse([task for task, options in build(mfg=True, constraints_data=False) if for_mfg_models(options)])
        ran = set(names(build(mfg=True, refresh=True)))
        self.assertFalse({"insert_mfg_tax_data", "insert_mfg_billing_data", policies} & ran, "not on a refresh")
        self.assertIn("activate_ledger_rule_filters", names(build(mfg=True, qb=False, refresh=True)))

    def test_manufacturing_steps_follow_their_flags_and_take_their_own_options(self):
        off = {"dro": {"insert_mfg_dro_data", "update_product_fulfillment_decomp_rules"},
               "tax": {"insert_mfg_tax_data"}, "mfg_core": {"apply_context_mfg"},
               "billing": {"insert_mfg_billing_data", "create_sequence_policies", "activate_ledger_rule_filters"},
               "approvals": {"insert_qb_approvals_data"}, "index_and_search": {"productsearch.json"}}

        def build(**flags):
            return [(task, options) for task, when, options in steps()
                    if runs(when, {**CUSTOM, "qb": False, "quantumbit": False, "badger": True, "mfg": True,
                                   "mfg_core": True, "index_and_search": True, **flags})]

        def names(ran):  # the task, and the file it applies: guided selling configures the index too
            return {name for task, options in ran for name in (task, Path(options.get("path") or "").name)}
        ran = build()
        self.assertLessEqual(set().union(*off.values()), names(ran))
        # The context plan binds fields the running user must be able to see, or the binding is cleared.
        order = [(task, options.get("access_set")) for task, options in ran]
        self.assertLess(order.index(("assign_org_access", "mfg_core_groups")), order.index(("apply_context_mfg", None)))
        for flag, gone in off.items():
            with self.subTest(off=flag):
                self.assertFalse(gone & names(build(**{flag: False})))
        self.assertEqual([Path(o["plan_dir"]).name for t, o in ran if t == "create_sequence_policies"], ["mfg-billing"])
        self.assertEqual([o["index_and_search"] for t, o in ran if t == "configure_product_discovery_settings"],
                         ["$project_config.project__custom__index_and_search"])

    def test_rebates_add_their_own_steps_last_and_change_no_other_build(self):
        own = ["deploy_post_manufacturing_rebates", "insert_mfg_rebates_data"]

        def build(**flags):
            return [(task, options) for task, when, options in steps() if runs(when, {**CUSTOM, **flags})]

        self.assertIs(CUSTOM["mfg_rebates"], False)
        base = {**CUSTOM, "mfg_core": True, "mfg": True}
        del base["mfg_rebates"]
        for name in [None, *(f for f in FLAGS if f != "mfg_rebates")]:
            flags = {**base, **({name: not base[name]} if name else {})}
            with self.subTest(flipped=name):
                off, on = build(mfg_rebates=False, **flags), build(mfg_rebates=True, **flags)
                self.assertFalse(set(own) & {task for task, _ in off})
                self.assertEqual([step for step in on if step[0] not in own], off, "it only adds steps")
                self.assertEqual([task for task, _ in on if task in own], own, "the job before the data that names it")
        order = [task for task, _ in build(mfg=True, mfg_core=True, mfg_rebates=True)]
        for task in ("deploy_post_manufacturing_settings", "deploy_post_manufacturing_core", "insert_mfg_dro_data"):
            self.assertLess(order.index(task), order.index(own[0]), task)
        both = [task for task, _ in build(mfg=True, mfg_core=True, mfg_aaf=True, mfg_rebates=True)]
        self.assertLess(both.index("insert_mfg_aaf_data"), both.index(own[0]), "forecasting creates the account")
        self.assertEqual(both[both.index(own[0]):][:2], own)
        last = max(i for i, (task, options) in enumerate(build(mfg=True, mfg_core=True, mfg_rebates=True))
                   if options.get("access_set") == "mfg_core_groups")
        self.assertLess(last, order.index(own[0]), "the running user needs the rebate objects")
        self.assertNotIn("create_test_rebate_journal", {task for task, _, _ in steps()}, "test data, run by hand")

    def test_rebates_need_the_core_and_analytics(self):
        on = {**CUSTOM, "mfg_core": True, "mfg_rebates": True}
        self.assertEqual(fr.report(fr.check(on)), "")
        for flag, rule in (("mfg_core", "mfg-rebates-needs-mfg-core"), ("analytics", "mfg-rebates-needs-analytics")):
            self.assertEqual(ids(fr.check({**on, flag: False}).errors), [rule])
            self.assertNotIn(rule, ids(fr.check({**CUSTOM, flag: False}).errors), "only with rebates on")

    def test_manufacturing_guided_selling_only_adds_its_steps_in_order(self):
        index = "datasets/search_index/mfg_guidedselling.json"
        own = ["deploy_post_manufacturing_guidedselling", ["RLM_MFG_Guided_Selling"],
               "insert_mfg_guidedselling_products_data", index]

        def build(**flags):  # each step as the file or permission sets it applies, else as its task
            ran = [(task, options) for task, when, options in steps() if runs(when, {**CUSTOM, "mfg": True, **flags})]
            return [options.get("api_names") if task == "assign_permission_sets" else
                    options["path"] if task == "configure_search_index" else task for task, options in ran], ran

        self.assertIs(CUSTOM["mfg_guidedselling"], False)
        for name in [None, *(f for f in FLAGS if f not in ("mfg", "mfg_guidedselling"))]:
            flags = {name: not CUSTOM[name]} if name else {}
            with self.subTest(flipped=name):
                off, on = build(**flags)[1], build(mfg_guidedselling=True, **flags)[1]
                at = [task for task, _ in on].index(own[0])
                rest = on[:at] + on[at + 4:]
                if name == "qb":  # with no QuantumBit script, these are the build's first, and sellers need access to them
                    access = ("deploy_post_guidedselling_access", "grant_guided_selling_access")
                    self.assertEqual([task for task, _ in rest if task in access], list(access))
                    rest = [step for step in rest if step[0] not in access]
                self.assertEqual(rest, off, "it only adds four steps")
        order = build(mfg_guidedselling=True, index_and_search=True)[0]
        at = order.index(own[0])
        self.assertEqual(order[at:at + 4], own)
        for task in ("insert_mfg_pcm_data", "insert_mfg_tax_data", "insert_mfg_billing_data", "deploy_post_guidedselling"):
            self.assertLess(order.index(task), at, task)
        self.assertLess(order.index(index), order.index("rebuild_search_index"))

        on = {**CUSTOM, "mfg": True, "mfg_core": True, "mfg_guidedselling": True, "index_and_search": True}
        self.assertEqual(ids(fr.check(on).errors), [])
        for flag, need in (("guidedselling", "guidedselling"), ("mfg", "mfg"), ("index_and_search", "search")):
            rule = f"mfg-guidedselling-needs-{need}"
            self.assertEqual(ids(fr.check({**on, flag: False}).errors), [rule])
            self.assertNotIn(rule, ids(fr.check({**CUSTOM, flag: False}).errors), "only with the flag on")
        # QuantumBit's guided selling finds nothing without product search either, and that build goes on.
        self.assertEqual((CUSTOM["guidedselling"], CUSTOM["index_and_search"]), (True, False))

    def test_a_first_search_index_is_built_before_the_setting_that_needs_one(self):
        """Product Discovery Settings refuses Index and Search while the org has no active index."""
        first, wait, setting, last = ("start_first_search_index", "wait_for_search_index",
                                      "configure_product_discovery_settings", "rebuild_search_index")

        def build(**flags):
            return [(task, options) for task, when, options in steps() if runs(when, {**CUSTOM, **flags})]

        def names(ran):
            return [task for task, _ in ran]

        self.assertIs(CUSTOM["index_and_search"], False)
        self.assertEqual(CCI["tasks"][first]["class_path"], CCI["tasks"][last]["class_path"])
        # A refusal (a rebuild too soon after another) must not stop a data load; the wait stops the build.
        self.assertIs(CCI["tasks"][first]["options"]["raise_on_failure"], False)
        for data in ({"qb": True}, {"qb": False, "mfg": True}, {"qb": True, "mfg": True},
                     {"qb": True, "q3": True}, {"qb": True, "mfg": True, "badger": True, "quantumbit": False}):
            with self.subTest(**data):
                order = names(build(index_and_search=True, **data))
                self.assertEqual([order.count(t) for t in (first, wait, setting, last)], [1, 1, 1, 1])
                self.assertLess(order.index(first), order.index(wait))
                self.assertEqual(order[order.index(wait) + 1:][:2], ["reconfigure_pricing_discovery", setting])
                self.assertLess(order.index("configure_search_index", order.index(wait)), order.index(last))
                loads = [order.index(t) for flow in ("prepare_product_data", "prepare_pricing_data")
                         for t, _, _ in steps(flow) if t.startswith("insert_") and t in order]
                self.assertTrue(loads)
                self.assertLess(max(loads), order.index(first), "the first index holds the products and prices")
                # The flag adds the three steps and nothing else; the setting itself is an option.
                off = names(build(**data))
                added = [first, wait, "configure_search_index"]
                at = [order.index(first), order.index(wait), order.index(setting) + 1]
                self.assertEqual([order[i] for i in at], added)
                self.assertEqual([t for i, t in enumerate(order) if i not in at], off)
        # Without the flag, or without data, no flag set has either step.
        for name in [None, *(f for f in FLAGS if f != "index_and_search")]:
            for flags in ({}, {"mfg": True, "mfg_core": True}):
                ran = names(build(**flags, **({name: not {**CUSTOM, **flags}[name]} if name not in (None, *flags) else {})))
                self.assertFalse({first, wait} & set(ran), name)
        self.assertFalse({first, wait} & set(names(build(index_and_search=True, qb=False, mfg=False))))

    def test_each_manufacturing_script_asks_its_questions_word_for_word(self):
        bundle = REPO / "unpackaged/post_manufacturing_guidedselling"
        ns = {"m": "http://soap.sforce.com/2006/04/metadata"}
        questions = {}
        for path in bundle.glob("AssessmentQuestions/*.aq-meta.xml"):
            root = ET.parse(path).getroot()
            name = root.findtext("m:developerName", None, ns)
            self.assertEqual(path.name, f"{name}.aq-meta.xml")
            version = "m:assessmentQuestionVersion/m:"
            questions[name] = (root.findtext("m:dataType", None, ns), root.findtext(version + "questionText", None, ns),
                               root.findtext(version + "responseValues", None, ns).split("\n"))
        shared = {path.name.removesuffix("_1.os-meta.xml").replace("_", "|")
                  for path in (REPO / "unpackaged/post_guidedselling/omniScripts").glob("*.os-meta.xml")}
        asked = {}
        for path in bundle.glob("omniScripts/*.os-meta.xml"):
            script = ET.parse(path).getroot()
            parts = [script.findtext(f"m:{part}", None, ns) for part in ("type", "subType", "language")]
            named = "_".join([*parts, str(int(float(script.findtext("m:versionNumber", None, ns))))])
            self.assertEqual((path.name, script.findtext("m:uniqueName", None, ns)), (f"{named}.os-meta.xml", named),
                             "the platform names a script from what is in the file")
            embedded = [key.text for key in script.iter(f"{{{ns['m']}}}embeddedOmniScriptKey")]
            self.assertEqual(embedded, ["ProductGuidedSelection|Integration|English"], "it saves the answers")
            self.assertLessEqual(set(embedded), shared, "guidedselling deploys it")
            for element in script.iter(f"{{{ns['m']}}}childElements"):
                index = element.findtext("m:uniqueIndex", None, ns)  # what the platform finds the question by
                if index is None:
                    continue
                shown = json.loads(element.findtext("m:propertySetConfig", None, ns))
                self.assertEqual(element.findtext("m:name", None, ns), index)
                self.assertNotIn(index, asked)
                asked[index] = (element.findtext("m:type", None, ns).replace("-", ""), shown["label"],  # Multi-select
                                [option["value"] for option in shown["options"]])
                self.assertEqual([option["name"] for option in shown["options"]], asked[index][2])
        self.assertEqual(len(asked), 8)
        self.assertEqual(asked, questions)

    def test_each_guided_selling_field_holds_its_question_s_answers(self):
        bundle = REPO / "unpackaged/post_manufacturing_guidedselling"
        ns = {"m": "http://soap.sforce.com/2006/04/metadata"}
        answers = {}
        for path in bundle.glob("AssessmentQuestions/*.aq-meta.xml"):
            text = ET.parse(path).getroot().findtext("m:assessmentQuestionVersion/m:responseValues", None, ns)
            answers[path.name.split(".")[0] + "__c"] = text.split("\n")
        fields = {}
        for path in bundle.glob("objects/Product2/fields/*.field-meta.xml"):
            root = ET.parse(path).getroot()
            self.assertEqual(path.name.split(".")[0], root.findtext("m:fullName", None, ns))
            self.assertEqual(root.findtext("m:type", None, ns), "MultiselectPicklist", f"{path.name}: a product fits several")
            self.assertEqual(root.findtext("m:valueSet/m:restricted", None, ns), "true", f"{path.name}: only the answers")
            choices = root.findall("m:valueSet/m:valueSetDefinition/m:value", ns)
            for choice in choices:
                answer = choice.findtext("m:fullName", None, ns)
                self.assertEqual(choice.findtext("m:label", None, ns), answer, path.name)
                self.assertNotEqual(choice.findtext("m:isActive", None, ns), "false", f"{path.name}: {answer}")
            fields[path.name.split(".")[0]] = [choice.findtext("m:fullName", None, ns) for choice in choices]
        self.assertEqual(fields, answers)

        granted = ET.parse(bundle / "permissionsets/RLM_MFG_Guided_Selling.permissionset-meta.xml").getroot()
        self.assertLessEqual({child.tag.split("}")[1] for child in granted},
                             {"description", "fieldPermissions", "hasActivationRequired", "label", "license",
                              "objectPermissions"}, "it grants the fields and their object, nothing else")
        objects = [{item.tag.split("}")[1]: item.text for item in grant}
                   for grant in granted.findall("m:objectPermissions", ns)]
        self.assertEqual([{key for key, value in grant.items() if value != "false"} for grant in objects],
                         [{"object", "allowRead", "allowEdit"}])
        self.assertEqual(objects[0]["object"], "Product2")
        editable = {grant.findtext("m:field", None, ns) for grant in granted.findall("m:fieldPermissions", ns)
                    if grant.findtext("m:editable", None, ns) == "true"}
        self.assertEqual(editable, {f"Product2.{field}" for field in fields})
        searched = json.loads((REPO / "datasets/search_index/mfg_guidedselling.json").read_text(encoding="utf-8"))
        self.assertEqual({entry["name"] for entry in searched["indexConfigurations"] if entry["isSearchable"]}, set(fields))

        catalog = REPO / "datasets/sfdmu/mfg/en-US/mfg-pcm/Product2.csv"
        values = REPO / "datasets/sfdmu/mfg/en-US/mfg-guidedselling-products/Product2.csv"
        with catalog.open(encoding="utf-8", newline="") as file:
            products = {row["StockKeepingUnit"] for row in csv.DictReader(file)}
        with values.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(set(rows[0]), {"StockKeepingUnit", *fields})
        self.assertLessEqual({row["StockKeepingUnit"] for row in rows}, products)
        for field, allowed in fields.items():
            used = {answer for row in rows if row[field] != "#N/A" for answer in row[field].split(";")}
            self.assertEqual(used, set(allowed), f"{field}: each answer is on a product, and nothing else is")

    def test_the_manufacturing_templates_deploy_in_order_and_only_on_their_flag(self):
        folder = "unpackaged/post_manufacturing_docgen"
        own = [("deploy_post_manufacturing_docgen", folder),
               ("fix_document_template_binaries", f"{folder}/documentTemplates"),
               ("activate_mfg_docgen_templates", "scripts/apex/activateMfgDocgenTemplates.apex")]

        def build(**flags):
            return [(task, options.get("templates_dir") or options.get("path")) for task, when, options in steps()
                    if runs(when, {**CUSTOM, **flags})]

        for data in ({}, {"mfg": True, "mfg_core": True}, {"mfg_core": True}):
            with self.subTest(**data):
                off, on = build(**data), build(mfg_docgen=True, **data)
                self.assertFalse(set(own) & set(off))
                at = on.index(own[0])
                self.assertEqual(on[at:at + 3], own, "deploy, check the files, then activate")
                self.assertEqual(on[:at] + on[at + 3:], off, "the flag only adds its three steps")
                earlier = [task for task, _ in on[:at]]
                self.assertIn("deploy_post_docgen", earlier)
                self.assertIn("activate_docgen_templates", earlier)
                # Rebates come later still, on their own flag, which is off here.
                self.assertFalse([task for task, _ in on[at:] if task.startswith("insert_mfg_")])
        for name in set(FLAGS) - {"mfg_docgen"}:
            self.assertFalse(set(own) & set(build(**{name: not CUSTOM[name]})), name)
        self.assertEqual(ids(fr.check({**CUSTOM, "mfg_docgen": True, "docgen": False}).errors), ["mfg-docgen-needs-docgen"])
        self.assertEqual(fr.report(fr.check({**CUSTOM, "mfg_docgen": True})), "")
        without_clm = fr.check({**CUSTOM, "mfg_docgen": True, "clm": False})
        self.assertEqual((ids(without_clm.errors), ids(without_clm.warnings)), ([], ["mfg-docgen-expects-clm"]))

    def test_the_manufacturing_templates_ship_with_what_they_name(self):
        """The activation script names every template of the bundle; each mapper is here or in post_docgen."""
        bundle, shared = REPO / "unpackaged/post_manufacturing_docgen", REPO / "unpackaged/post_docgen"
        metas = [path.read_text(encoding="utf-8") for path in (bundle / "documentTemplates").glob("*.dt-meta.xml")]
        script = (REPO / "scripts/apex/activateMfgDocgenTemplates.apex").read_text(encoding="utf-8")
        listed = re.search(r"new Set<String>\{([^}]*)\}", script).group(1)
        self.assertEqual(sorted(re.findall(r"<name>(.*?)</name>", "".join(metas))), sorted(re.findall(r"'(\w+)'", listed)))

        def mappers(folder):
            return {path.name.rsplit("_", 1)[0] for path in (folder / "omniDataTransforms").glob("*.rpt-meta.xml")}
        self.assertFalse(mappers(bundle) & mappers(shared), "a copy here would replace the shared mapper")
        for path in (bundle / "omniDataTransforms").glob("*.rpt-meta.xml"):
            text, stem = path.read_text(encoding="utf-8"), path.name.removesuffix(".rpt-meta.xml")
            self.assertEqual(re.findall(r"<uniqueName>(.*?)<", text), [stem])
            self.assertEqual(set(re.findall(r"<name>(.*?)<", text)), {stem.rsplit("_", 1)[0]})

        def kind(mapper):
            source, = [p for root in (bundle, shared) for p in (root / "omniDataTransforms").glob(f"{mapper}_*.rpt-meta.xml")]
            return re.search(r"^    <type>(.*?)<", source.read_text(encoding="utf-8"), re.M).group(1)
        fields = ("extractOmniDataTransformName", "mapperOmniDataTransformName", "usageType")
        shipped = {}
        for path in (bundle / "documentTemplates").glob("*.dt-meta.xml"):
            text = path.read_text(encoding="utf-8")
            extract, transform, usage = [re.search(rf"<{field}>(.*?)<", text).group(1) for field in fields]
            self.assertEqual((kind(extract), kind(transform)), ("Extract", "Transform"), path.name)
            self.assertEqual(re.findall(r"<uniqueName>(.*?)<", text), [path.name.removesuffix(".dt-meta.xml")])
            shipped[re.search(r"<name>(.*?)<", text).group(1)] = (extract, transform, usage)
        self.assertEqual(shipped, {
            "RLM_MFG_Price_Contract": ("RLMMFGPriceContractExtract", "RLMMFGPriceContractTransform",
                                       "Contract_Lifecycle_Management"),
            "RLM_MFG_Sales_Proposal_Document": ("RLMQuoteProposalExtract", "RLMQuoteProposalTransform",
                                                "Revenue_Lifecycle_Management")})

    def test_the_manufacturing_activation_fails_on_a_missing_template(self):
        """Read as text: every listed name is looked up, and the throw comes before the update."""
        script = (REPO / "scripts/apex/activateMfgDocgenTemplates.apex").read_text(encoding="utf-8")
        code = " ".join(re.sub(r"//.*", "", script).split())
        steps_in_order = ["WHERE Name IN :mfgTemplateNames", "for (String expected : mfgTemplateNames) {"
                          " if (!latestByName.containsKey(expected)) { missingTemplates.add(expected); } }"
                          " if (!missingTemplates.isEmpty()) { throw new ", "update toActivate;"]
        places = [code.find(step) for step in steps_in_order]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places))

    def test_every_data_mapper_item_has_its_own_key(self):
        """The release's reference calls the key globally unique; a copied mapper must not keep the original's."""
        owners = {}
        for path in REPO.glob("unpackaged/**/*.rpt-meta.xml"):
            for key in re.findall(r"<globalKey>(.*?)<", path.read_text(encoding="utf-8")):
                owners.setdefault(key, []).append(path.name)
        self.assertTrue(owners)
        self.assertEqual({key: names for key, names in owners.items() if len(names) > 1}, {})

    def test_the_price_table_puts_each_token_under_its_heading(self):
        with zipfile.ZipFile(REPO / "unpackaged/post_manufacturing_docgen/documentTemplates/RLM_MFG_Price_Contract_1.dt") as doc:
            xml = doc.read("word/document.xml").decode("utf-8")
        table = next(t for t in re.findall(r"<w:tbl>.*?</w:tbl>", xml, re.S) if "{{#Items}}" in re.sub(r"<[^>]+>", "", t))
        rows = [["".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)<", cell)) for cell in re.findall(r"<w:tc>.*?</w:tc>", line, re.S)]
                for line in re.findall(r"<w:tr[ >].*?</w:tr>", table, re.S)]
        self.assertEqual(rows, [
            ["Product", "Start Date", "End Date", "Contracted Discount", "Contracted Unit Price"],
            ["{{#Items}}{{ProdName}}", "{{ItemStartDate}}", "{{ItemEndDate}}",
             "{{#PercentDiscount}}{{Value}}%{{/PercentDiscount}}{{#AmountDiscount}}{{Value}}{{/AmountDiscount}}",
             "{{Price}}{{/Items}}"]])

    def test_the_manufacturing_templates_ask_only_for_what_their_transform_gives(self):
        """A token the transform does not output prints blank; review marks and names would ship to every org."""
        bundle, shared = REPO / "unpackaged/post_manufacturing_docgen", REPO / "unpackaged/post_docgen"
        for path in sorted((bundle / "documentTemplates").glob("*.dt")):
            meta = Path(f"{path}-meta.xml").read_text(encoding="utf-8")
            mapper = re.search(r"<mapperOmniDataTransformName>(.*?)<", meta).group(1)
            source, = [p for root in (bundle, shared) for p in (root / "omniDataTransforms").glob(f"{mapper}_*.rpt-meta.xml")]
            given = set(re.findall(r"<outputFieldName>(.*?)<", source.read_text(encoding="utf-8")))
            with zipfile.ZipFile(path) as doc:
                parts = {name: doc.read(name).decode("utf-8") for name in doc.namelist() if name.endswith(".xml")}
            asked = set()
            for name, xml in parts.items():
                if not re.match(r"word/(document|header|footer|footnotes|endnotes)", name):
                    continue
                inside = []
                for kind, token in re.findall(r"\{\{([#/]?)([^{}]+)\}\}", "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)<", xml))):
                    if kind == "/":
                        self.assertEqual(inside.pop(), token, f"{path.name}: sections close in order")
                    elif kind == "#":
                        inside.append(token)
                    else:
                        asked.add(":".join([*inside, token]))
                self.assertEqual(inside, [], f"{path.name}: every section closes")
            with self.subTest(template=path.name):
                self.assertTrue(asked)
                # An IF_ section is one formula output; the fields inside it are the document's own.
                self.assertEqual({t for t in asked if re.sub(r"^IF_\w+:", "", t) not in given}, set())
                self.assertEqual({t.split(":")[0] for t in asked if t.startswith("IF_")} - given, set())
                self.assertEqual(set(re.search(r"<tokenList>(.*?)<", meta).group(1).split(",")), asked)
                self.assertFalse([n for n in parts if "comments" in n or n.endswith("people.xml")])
                self.assertFalse([n for n, xml in parts.items() if re.search(r"<w:(ins|del|moveFrom|moveTo)\b|w:author=|<w:comment(Range|Reference)", xml)])
                self.assertNotRegex(parts["docProps/app.xml"], r"<(Company|Manager)>[^<]")
                for field in ("dc:creator", "cp:lastModifiedBy"):
                    self.assertRegex(parts["docProps/core.xml"], rf"<{field}(/>|></{field}>)")

    def test_the_price_contract_mappers_read_what_the_contract_prints(self):
        """The engine reports no wrong path, join or format: the field prints blank or wrong, and the run succeeds."""
        def items(mapper):
            path = REPO / f"unpackaged/post_manufacturing_docgen/omniDataTransforms/{mapper}_1.rpt-meta.xml"
            found = re.findall(r"<omniDataTransformItem>(.*?)</omniDataTransformItem>", path.read_text(encoding="utf-8"), re.S)
            return [dict(re.findall(r"<(\w+)>(.*?)</", item)) for item in found]

        def mapped(rows):
            return sorted((i["outputFieldName"], i["inputFieldName"], i.get("outputFieldFormat", "")) for i in rows)
        extract, transform = items("RLMMFGPriceContractExtract"), items("RLMMFGPriceContractTransform")
        date, row = "Date(MM/dd/yyyy)", "Contract:Items"
        self.assertEqual({i["disabled"] for i in extract + transform}, {"false"})
        queries = sorted((i for i in extract if float(i["outputCreationSequence"]) == 0),
                         key=lambda i: float(i["inputObjectQuerySequence"]))
        self.assertEqual(list(dict.fromkeys(i["outputFieldName"] for i in queries)),
                         ["Contract", "Contract:Account", row, f"{row}:Item", f"{row}:PercentRow", f"{row}:AmountRow"])
        self.assertEqual(len({i["inputObjectQuerySequence"] for i in queries}), 6)
        self.assertEqual({(i["filterOperator"], i["filterGroup"]) for i in queries}, {("=", "0.0")}, "one group: AND")
        self.assertEqual(sorted((i["outputFieldName"], i["inputObjectName"], i["inputFieldName"], i["filterValue"])
                                for i in queries), sorted([
            ("Contract", "Contract", "Id", "Id"), ("Contract:Account", "Account", "Id", "Contract:AccountId"),
            (row, "ContractItemPrice", "ContractId", "Id"), (f"{row}:Item", "Product2", "Id", f"{row}:ItemId"),
            (f"{row}:PercentRow", "ContractItemPrice", "Id", f"{row}:Id"),
            (f"{row}:PercentRow", "ContractItemPrice", "DiscountType", "&apos;AdjustmentPercentage&apos;"),
            (f"{row}:AmountRow", "ContractItemPrice", "Id", f"{row}:Id"),
            (f"{row}:AmountRow", "ContractItemPrice", "DiscountType", "&apos;AdjustmentAmount&apos;")]))
        fields = mapped(i for i in extract if float(i["outputCreationSequence"]) != 0)
        self.assertEqual(fields, sorted([
            ("StartDate", "Contract:StartDate", date), ("EndDate", "Contract:EndDate", date),
            ("AccountName", "Contract:Account:Name", ""), ("Street", "Contract:Account:ShippingStreet", ""),
            ("City", "Contract:Account:ShippingCity", ""), ("State", "Contract:Account:ShippingState", ""),
            ("ZipCode", "Contract:Account:ShippingPostalCode", ""), ("Items:ProdName", f"{row}:Item:Name", ""),
            ("Items:ItemStartDate", f"{row}:StartDate", date), ("Items:ItemEndDate", f"{row}:EndDate", date),
            ("Items:PercentDiscount:Value", f"{row}:PercentRow:DiscountValue", "Number"),
            ("Items:AmountDiscount:Value", f"{row}:AmountRow:DiscountValue", "Currency"),
            ("Items:Price", f"{row}:Price", "")]))
        self.assertEqual(mapped(transform), sorted(
            (name, name, "Currency" if name == "Items:Price" else "") for name, _, _ in fields))

    def test_account_forecasting_only_adds_its_steps_in_order_after_what_they_need(self):
        forecast = [  # the forecast set names the dimension and the fields; the load needs all of it
            ("deploy_post_manufacturing_aaf_fields", None), ("deploy_post_manufacturing_aaf_permissions", None),
            ("assign_permission_sets", ["RLM_MFG_AAF"]), ("deploy_post_manufacturing_aaf_dim_source", None),
            ("deploy_post_manufacturing_aaf_forecast_set", None), ("insert_mfg_aaf_data", None)]

        def build(**flags):
            return [(task, options.get("api_names"), options.get("access_set")) for task, when, options in steps()
                    if runs(when, {**CUSTOM, **flags})]
        for qb in (False, True):
            with self.subTest(qb=qb):
                flags = {"mfg": True, "mfg_core": True, "qb": qb}
                without, ran = build(**flags), build(**flags, mfg_aaf=True)
                added = [step for step in ran if step[:2] in forecast]
                self.assertEqual([step[:2] for step in added], forecast)
                self.assertEqual([step for step in ran if step not in added], without)
                order = [(task, access) for task, _, access in ran]
                for earlier in (("deploy_post_manufacturing_settings", None), ("assign_org_access", "mfg_core_groups"),
                                ("insert_mfg_pcm_data", None)):
                    self.assertLess(order.index(earlier), order.index((forecast[0][0], None)), earlier)
        # Built past the rule: without the products there is nothing the load could attach to.
        flags = {"mfg": False, "mfg_core": True, "mfg_aaf": True}
        self.assertEqual([step[:2] for step in build(**flags) if step[:2] in forecast], forecast[:-1])
        self.assertEqual(RULES["mfg-aaf-needs-mfg"]["fails_at"], f"prepare_manufacturing/{forecast[0][0]}")
        for name in (None, *(flag for flag in FLAGS if flag != "mfg_aaf")):
            flags = {"mfg": True, "mfg_core": True, **({name: not CUSTOM[name]} if name else {})}
            self.assertFalse([step for step in build(**flags) if step[:2] in forecast], f"{name} flipped")
        folders = [CCI["tasks"][task]["options"]["path"] for task, _ in forecast if task.startswith("deploy_")]
        self.assertEqual(sorted(folders), sorted(str(folder.relative_to(REPO)) for folder in
                                                 (REPO / "unpackaged/post_manufacturing_aaf").iterdir() if folder.is_dir()))

    def test_data_pipelines_follow_the_analytics_flag_alone(self):
        """Every brand gets the setting. An earlier build with analytics off was refused it."""
        task = "deploy_post_analytics_settings"
        folder = "unpackaged/post_analytics_settings"
        folders = {str(p.parent.parent.relative_to(REPO)) for root in ("unpackaged", "force-app")
                   for p in (REPO / root).rglob("Analytics.settings-meta.xml")}
        self.assertEqual(folders, {folder})
        self.assertEqual({name for name, t in CCI["tasks"].items()
                          if (t.get("options") or {}).get("path") == folder}, {task})
        setting = REPO / folder / "settings/Analytics.settings-meta.xml"
        self.assertIn("<sonicEnabled>true</sonicEnabled>", setting.read_text())
        for name in [None, *(f for f in FLAGS if f != "analytics")]:
            flags = {**CUSTOM, **({name: not CUSTOM[name]} if name else {})}
            with self.subTest(flipped=name):
                for on in (True, False):
                    ran = [t for t, when, _ in steps() if runs(when, {**flags, "analytics": on})]
                    self.assertEqual(ran.count(task), int(on))

    def test_data_pipelines_keep_their_place_in_the_build(self):
        """With billing on, prepare_billing can recalculate RLM_RCB, which holds the Data Pipelines user's permissions."""
        task = "deploy_post_analytics_settings"
        root = CCI["flows"]["prepare_rlm_org"]["steps"][7]
        step = CCI["flows"]["prepare_quantumbit"]["steps"][19]
        self.assertEqual(root["flow"], "prepare_quantumbit")
        self.assertEqual(step["task"], task)
        self.assertFalse(root.get("ignore_failure") or step.get("ignore_failure"), "a refused setting stops the build")
        self.assertIsNone(root.get("when"), "every brand's build runs the flow")
        ran = [t for t, when, _ in steps() if runs(when, CUSTOM)]
        at = ran.index(task)
        self.assertEqual(ran[at - 2:at + 2],
                         ["deploy_post_integrations", "assign_permission_sets", task, "deploy_post_qb_images"])
        self.assertLess(at, ran.index("recalculate_billing_psg_after_settings"))
        self.assertLess(at, ran.index("enable_analytics_replication"))

    def test_rating_without_analytics_warns(self):
        rule = "rating-needs-analytics"
        self.assertNotIn(rule, ids(fr.check(CUSTOM).warnings))
        off = fr.check({**CUSTOM, "analytics": False})
        self.assertIn(rule, ids(off.warnings))
        self.assertNotIn(rule, ids(off.errors))
        self.assertNotIn(rule, ids(fr.check({**CUSTOM, "analytics": False, "rating": False}).warnings))


# -- the scan ---------------------------------------------------------------------------------

#: Folders whose files other metadata names by file name.
NAMED = {"flexipages", "classes", "flows", "permissionsets", "pages", "quickActions", "timelineObjectDefinitions",
         "staticresources", "contentassets", "tabs", "customPermissions", "namedCredentials", "externalCredentials",
         "messageChannels", "batchCalcJobDefinitions", "permissionsetgroups"}
TEXT = {".xml", ".cls", ".js", ".html", ".page", ".yml", ".cmp", ".trigger", ".json"}
APPS = REPO / "templates" / "applications"
PAGES = REPO / "templates" / "flexipages"

#: What the scan finds when the rule is broken.
SCANNED = {
    "ux-needs-billing": ({"billing_ui": False, "collections": False}, "templates/applications"),
    "tso-needs-billing": ({"ux": False, "billing_ui": False}, "unpackaged/post_tso/permissionsets"),
    "tso-pages-need-payments": ({}, "templates/applications/tso"),
    "billing-ui-pages-need-collections": ({}, "templates/flexipages/standalone/billing_ui"),
    "asset-actions-need-utils": ({}, "unpackaged/post_asset_lifecycle_actions"),
    "mfg-core-needs-constraints": ({}, "unpackaged/post_manufacturing_core/permissionsets"),
}
#: Rules the scan cannot see, and why.
NOT_SCANNED = {
    "billing-needs-tax": "deploy_billing_id_settings looks up records the tax data creates",
    "billing-needs-data": "deploy_billing_id_settings looks up records the billing data creates",
    "sample-data-needs-data": "the sample accounts' currencies are records of the pricing data",
    "mfg-docgen-needs-docgen": "the library is made by a task, and the scan does not read document templates",
    "mfg-needs-mfg-core": "the plan names the flows in its CSV files, which the scan does not read",
    "mfg-aaf-needs-mfg": "the forecast objects are the platform's, and the product codes are in the plan's CSV files",
    "mfg-rebates-needs-mfg-core": "the bundle and the plan name rebate objects the platform adds: no file here ships them",
    "mfg-rebates-needs-analytics": "a decision: only the job needs Data Pipelines, and no build step runs it",
    "mfg-guidedselling-needs-guidedselling": "a script names the one it embeds by type, and the scan reads no scripts",
    "mfg-guidedselling-needs-search": "a decision: the build finishes, but no answer finds a product",
    "mfg-guidedselling-needs-mfg": "the plan names the products in its CSV file, which the scan does not read",
    "q3-needs-qb": "a decision about what q3 means; nothing fails",
    "badger-without-quantumbit": "a choice of one brand; both bundles deploy, and the second one's logos do not show",
    "billing-ui-needs-billing": "Dispute, the object the pages lack, is the platform's: no file here ships it",
}
#: Files that may name something their flag set does not deploy: test helpers that look the persona
#: permission sets up by name at run time, so the deploy is not affected.
ACCEPTED = {"RLM_BillingUITestUsers.cls", "RLM_DocGenTestUsers.cls"}


def steps(flow="prepare_rlm_org"):
    """(task, when, options) of every task step, in run order."""
    for _, step in sorted(CCI["flows"][flow]["steps"].items(), key=lambda kv: float(kv[0])):
        if step.get("flow"):
            yield from steps(step["flow"])
        elif step.get("task"):
            options = (CCI["tasks"].get(step["task"]) or {}).get("options") or {}
            yield step["task"], step.get("when"), {**options, **(step.get("options") or {})}


def runs(when, flags):
    return ac.evaluate_when(when, flags, ORG) is True


def provided(path):
    """The name other metadata uses for the component this file is, or None."""
    parts = path.parts
    if path.parent.name == "objects":
        return None  # a stray file, such as .DS_Store: an object's own files are one folder down
    if "objects" in parts:
        sobject, rest = parts[parts.index("objects") + 1], parts[parts.index("objects") + 2]
        if rest == "fields":
            return f"{sobject}.{path.name.split('.')[0]}"
        return sobject if rest.endswith("object-meta.xml") and sobject.endswith(("__c", "__mdt", "__e")) else None
    for kind in ("lwc", "aura"):
        if kind in parts:
            return parts[parts.index(kind) + 1] if path.name.endswith("-meta.xml") else None
    if path.parent.name == "quickActions":
        return path.name.rsplit(".quickAction", 1)[0]
    if path.name.endswith(".flexipage-meta.xml") or (path.name.endswith("-meta.xml") and path.parent.name in NAMED):
        return path.name.split(".")[0]
    return None


def named(path, sobject):
    """Every word, and every pair joined by a dot, in the file without its comments."""
    if path.suffix not in TEXT or "__tests__" in path.parts or "staticresources" in path.parts:
        return set()
    text = re.sub(r"<!--.*?-->|/\*.*?\*/", "", path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
    if path.suffix == ".yml":
        text = re.sub(r"(?m)(^|\s)#.*$", "", text)
    if path.suffix in (".js", ".cls"):
        text = re.sub(r"(?m)(^|\s)//.*$", "", text)
    words = set(re.findall(r"\w+(?:\.\w+)?", text))
    words |= {part for word in words for part in word.split(".")}
    if sobject:  # a page names its fields as Record.X
        words |= {f"{sobject}.{name}" for name in re.findall(r"Record\.(\w+__c)", text)}
    own = path.parts[path.parts.index("objects") + 1] if "objects" in path.parts else \
        path.name.split("-")[0] if path.name.endswith(".layout-meta.xml") else None
    if own:  # a layout, list view or compact layout names its own object's fields without the object
        words |= {f"{own}.{name}" for name in re.findall(r"<(?:field|fields|columns)>(\w+__c)<", text)}
    if path.suffix == ".html":
        words |= {re.sub(r"-(\w)", lambda m: m[1].upper(), tag) for tag in re.findall(r"<c-([\w-]+)", text)}
    return words


class Bundle:
    def __init__(self, folder, page_objects=None):
        self.ships, self.names = set(), collections.defaultdict(set)
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix != ".md":
                name = provided(path)
                if name:
                    self.ships.add(name)
                for word in named(path, (page_objects or {}).get(path.name.split(".")[0])):
                    self.names[word].add(str(path.relative_to(REPO)))


class Scan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gates = {"unpackaged/pre": [None]}  # deploy_pre finds this folder by itself
        for _, when, options in steps():
            path = options.get("path")
            if isinstance(path, str) and path.startswith(("unpackaged/", "force-app")) and (REPO / path).is_dir():
                gates.setdefault(path.rstrip("/"), []).append(when)
        gates.pop("unpackaged/post_ux", None)  # assembled below from templates, for each flag set
        cls.bundles = [(lambda f, w=whens: any(runs(x, f) for x in w), Bundle(REPO / path))
                       for path, whens in gates.items()]
        objects = {p.name.split(".")[0]: found[1] for p in PAGES.rglob("*.flexipage-meta.xml")
                   if (found := re.search(r"<sobjectType>(\w+)", p.read_text(encoding="utf-8")))}
        pages = [((), PAGES / "base")]
        pages += [(gate, PAGES / "standalone" / folder) for folder, gate in ux._STANDALONE_ORDER]
        pages += [(gate, PAGES / "patches" / folder) for gate, folder in ux.FLEXIPAGE_PATCH_ORDER]
        # As scripts/ux assembles them: one version of the main app, and the conditional apps.
        apps = [(("tso",), "tso"), (("quantumbit", "!tso"), "quantumbit"), (("!quantumbit", "!tso"), "base"),
                (ux.BILLING_CORE_GATE, "conditional/billing"), (("billing_ui",), "conditional/billing_ui"),
                (("collections",), "conditional/collections"), (ux.MFG_REBATES_GATE, "conditional/mfg_rebates")]
        apps += [(gate, f"patches/{folder}") for gate, folder in ux.APP_PATCH_ORDER]
        pages += [(gate, APPS / folder) for gate, folder in apps]
        other = REPO / "templates"
        pages += [(gate, other / "layouts" / tier) for tier, gate in ux.LAYOUT_TIERS]
        pages += [((), other / "objects/base"), (("billing",), other / "objects/billing"),
                  (("collections",), other / "objects/collections"), ((), other / "profiles/base")]
        cls.templates = [folder for _, folder in pages]
        cls.bundles += [(lambda f, g=gate: f["ux"] and ux.gate_enabled(g, f), Bundle(folder, objects))
                        for gate, folder in pages]
        shipped = set().union(*(bundle.ships for _, bundle in cls.bundles))
        # Short and plain words would match text that is not a reference.
        cls.known = {name for name in shipped if len(name) > 7 and re.search(r"rlm|_", name, re.I)}

    def missing(self, flags):
        """{name: files} of the repository's components this flag set names and does not deploy."""
        active = [bundle for on, bundle in self.bundles if on(flags)]
        absent = self.known - set().union(*(bundle.ships for bundle in active))
        found = {}
        for bundle in active:
            for name in bundle.names.keys() & absent:
                files = {f for f in bundle.names[name] if Path(f).name not in ACCEPTED}
                if files:
                    found.setdefault(name, set()).update(files)
        return found

    def test_the_scan_still_sees_the_repository(self):
        # A standalone or patch gate may have no folder; every other folder is named here.
        optional = (PAGES / "standalone", PAGES / "patches")
        moved = [str(f) for f in self.templates if not f.is_dir() and f.parent not in optional]
        self.assertEqual(moved, [], "a template folder moved: follow it here")
        self.assertGreater(len(self.known), 400)

    def test_a_file_directly_under_objects_is_no_component(self):
        folder = Path("unpackaged/x/objects")
        self.assertIsNone(provided(folder / ".DS_Store"))
        self.assertIsNone(provided(folder / "A__c" / ".DS_Store"))
        self.assertEqual(provided(folder / "A__c" / "A__c.object-meta.xml"), "A__c")
        self.assertEqual(provided(folder / "A__c" / "fields" / "B__c.field-meta.xml"), "A__c.B__c")

    def test_every_error_rule_is_scanned_or_says_why_not(self):
        self.assertEqual(ERRORS, {*SCANNED, *NOT_SCANNED})

    def test_every_scanned_rule_is_still_needed(self):
        """If nothing is missing any more, the build was fixed and the rule should go."""
        for name, (also, where) in SCANNED.items():
            with self.subTest(name):
                flags = {**broken(RULES[name]), **also}
                self.assertEqual(ids(fr.check(flags).errors), [name])
                files = set().union(set(), *self.missing(flags).values())
                self.assertTrue([f for f in files if f.startswith(where)], sorted(files))
                self.assertEqual(self.missing({**flags, **RULES[name]["needs"]}), {})

    def test_no_rule_is_missing(self):
        """Flag sets that obey the error rules must deploy everything they name. If this fails, fix the
        build, or add a rule to config/flag_rules.yml."""
        sets = [CUSTOM] + [{**CUSTOM, **s["flag_overrides"]} for s in SCENARIOS]
        sets += [{**CUSTOM, name: not CUSTOM[name]} for name in FLAGS]
        pick = random.Random(616)
        while len(sets) < 400:
            sets.append({**CUSTOM, **{name: pick.random() < 0.5 for name in FLAGS}})
        checked = 0
        for flags in sets:
            if fr.check(flags).errors:
                continue
            checked += 1
            found = self.missing(flags)
            if found:
                changed = {name: flags[name] for name in FLAGS if flags[name] != CUSTOM[name]}
                self.fail(f"with {changed}: {({k: sorted(v) for k, v in found.items()})}")
        self.assertGreater(checked, 60)
        print(f"{checked} flag sets scanned")


if __name__ == "__main__":
    unittest.main()
