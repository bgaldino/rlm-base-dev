"""Each data load of a build runs after the deploys that add the custom fields its plan fills.

    python tests/sfdmu/test_load_order.py

SFDMU leaves out a field the org does not have yet, and the load task then fails unless it lists the
field in `ignore_dropped_fields`. This finds such a field without an org: it walks prepare_rlm_org for
many flag sets and compares the custom fields each plan has values for with those deployed so far. It
cannot see a standard field that a setting or license adds, or whether the user may see a field.
"""
import functools
import json
import re
import sys
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

import sfdmu_export  # noqa: E402
from tasks import access_catalog as ac  # noqa: E402
from tasks import flag_rules as fr  # noqa: E402

CCI = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
CUSTOM = CCI["project"]["custom"]
SCENARIOS = json.loads((REPO / "scripts/build_harness/scenarios.json").read_text(encoding="utf-8"))["scenarios"]
ORG = {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"}


def steps(flow="prepare_rlm_org", gates=()):
    """(task, options, whens) of every task step, in run order."""
    for _, step in sorted(CCI["flows"][flow]["steps"].items(), key=lambda kv: float(kv[0])):
        whens = gates + ((step["when"],) if step.get("when") else ())
        if step.get("flow") and step["flow"] != "None":
            yield from steps(step["flow"], whens)
        elif step.get("task") and step["task"] != "None":
            task = CCI["tasks"].get(step["task"]) or {}
            yield step["task"], {**(task.get("options") or {}), **(step.get("options") or {})}, whens


STEPS = list(steps())


@functools.lru_cache(maxsize=None)
def deployed_by(folder):
    """The custom fields (Object.Field) in a folder of metadata."""
    return {f"{path.parent.parent.name}.{path.name.split('.')[0]}" for path in (REPO / folder).rglob("*.field-meta.xml")}


@functools.lru_cache(maxsize=None)
def filled_by(plan):
    """The custom fields (Object.Field) that a plan loads and a CSV row has a value for."""
    found = set()
    config = json.loads((REPO / plan / "export.json").read_text(encoding="utf-8"))
    for object_set in config.get("objectSets") or [config]:
        for item in object_set["objects"]:
            query = re.match(r"\s*SELECT\s+(.*?)\s+FROM\s+(\w+)", item["query"], re.I | re.S)
            if item.get("excluded") or item.get("operation") == "Readonly" or not query:
                continue
            for column in query.group(1).split(","):
                field = re.sub(r"__r$", "__c", column.strip().split(".")[0])
                if field.endswith("__c") and sfdmu_export.count_filled_rows(str(REPO / plan), query.group(2), field):
                    found.add(f"{query.group(2)}.{field}")
    return found


def walk(flags):
    """({load task: the fields its plan fills that no earlier step deployed}, the fields left empty for good).

    A field is left empty for good when the org ends up with it and no load fills it after its deploy."""
    org, missing, unfilled = set(), {}, set()
    for name, options, whens in STEPS:
        if any(ac.evaluate_when(when, flags, ORG) is False for when in whens):
            continue
        path = "unpackaged/pre" if name == "deploy_pre" else options.get("path")
        plan = options.get("pathtoexportjson")
        if isinstance(path, str) and path.startswith(("unpackaged/", "force-app")):
            org |= deployed_by(path)
        elif plan and "Load" in CCI["tasks"][name]["class_path"].rsplit(".", 1)[1]:
            missing[name] = filled_by(plan) - org
            unfilled = (unfilled - filled_by(plan)) | missing[name]
    return missing, unfilled & org


class LoadOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        switches = [name for name, value in CUSTOM.items() if isinstance(value, bool)]
        sets = [{**CUSTOM, **scenario["flag_overrides"]} for scenario in SCENARIOS]
        sets += [{**CUSTOM, name: not CUSTOM[name]} for name in switches]
        sets += [{**CUSTOM, **{name: True for name in switches if name != "badger"}}]  # everything at once
        cls.found, cls.lost = {}, set()
        cls.checked = 0
        for flags in [CUSTOM] + sets:
            if not fr.check(flags).errors:
                cls.checked += 1
                missing, lost = walk(flags)
                cls.lost |= lost
                for task, fields in missing.items():
                    cls.found.setdefault(task, set()).update(fields)

    def test_the_walk_sees_the_loads(self):
        self.assertGreater(self.checked, 30)
        self.assertLessEqual({"insert_quantumbit_prm_data", "insert_quantumbit_prm_pricing_data", "insert_mfg_pcm_data",
                              "insert_mfg_guidedselling_products_data", "insert_mfg_aaf_data"}, set(self.found))
        self.assertIn("Product2.RLM_MFG_Generator_Application__c", filled_by("datasets/sfdmu/mfg/en-US/mfg-guidedselling-products"))

    def test_a_load_lists_exactly_the_custom_fields_that_come_later_or_never(self):
        for task, fields in self.found.items():
            with self.subTest(task):
                listed = (CCI["tasks"][task]["options"].get("ignore_dropped_fields") or [])
                self.assertEqual(sorted(fields), sorted(name for name in listed if name.endswith("__c")))

    def test_a_field_deployed_after_its_load_is_filled_by_a_later_one(self):
        """Listing a field lets its load pass; the value must still land on the builds that get the field."""
        self.assertEqual(self.lost, set())

    def test_a_load_the_walk_does_not_reach_lists_no_custom_field(self):
        """Nothing here could check it."""
        for task, config in CCI["tasks"].items():
            if task not in self.found:
                listed = (config.get("options") or {}).get("ignore_dropped_fields") or []
                self.assertEqual([name for name in listed if name.endswith("__c")], [], task)


if __name__ == "__main__":
    unittest.main()
