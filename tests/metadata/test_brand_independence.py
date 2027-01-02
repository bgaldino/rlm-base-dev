"""A build with quantumbit off must complete: nothing that runs without the flag may need the QuantumBit bundle.

    python tests/metadata/test_brand_independence.py

Reads cumulusci.yml, the deployed folders, the page templates, and the qb and mfg product plans. No org needed.
"""
import csv
import itertools
import re
import struct
import sys
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from tasks import access_catalog as ac  # noqa: E402
from tasks import flag_rules as fr  # noqa: E402

ORG = {"org_type": "Enterprise Edition", "scratch": True, "name": "dev"}
BRAND = REPO / "unpackaged" / "post_quantumbit"
BADGER = REPO / "unpackaged" / "post_badger"  # the manufacturing demo brand
SETUP_GUIDE = REPO / "unpackaged" / "post_setup_guide"  # deployed only with quantumbit too
PLACEHOLDERS = REPO / "unpackaged" / "post_brand_placeholders"
IMAGES = REPO / "unpackaged" / "post_qb_images"
MFG_IMAGES = REPO / "unpackaged" / "post_mfg_images"
# What the Badger bundle shipped before its names started with RLM_MFG_. The theme was named just "Badger", which is also
# the word in labels, so only its activation is matched.
OLD_BADGER_NAMES = {"LEXTHEMINGBadger", "BadgerEquipmentprimarylogocolor1", "BadgerEquipmentprimarylogocolor2"}
OLD_BADGER_THEME = "<activeThemeName>Badger<"
NEUTRAL = {"RLM_Brand_Logo", "RLM_Brand_Logo_Square"}
TEXT = {".xml", ".yml", ".cls", ".js", ".html", ".page", ".json"}  # files that can name a component


def assets(folder):
    return {p.name.split(".")[0] for p in (folder / "contentassets").glob("*.asset-meta.xml")}


def shipped(folder):
    """(metadata folder, name) of every component in a bundle; settings files are not components others name."""
    return {(p.parent.name, p.name.split(".")[0]) for p in folder.rglob("*-meta.xml") if p.parent.name != "settings"}


def png_size(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", data[16:24])


class BrandIndependence(unittest.TestCase):
    maxDiff = None
    @classmethod
    def setUpClass(cls):
        cls.cci = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
        cls.custom = cls.cci["project"]["custom"]

    def steps(self, flow="prepare_rlm_org", when=()):
        """(task, options, whens) of every task step under a flow, in run order."""
        for _, step in sorted(self.cci["flows"][flow]["steps"].items(), key=lambda kv: float(kv[0])):
            gates = when + ((step["when"],) if step.get("when") else ())
            if step.get("flow") and step["flow"] != "None":
                yield from self.steps(step["flow"], gates)
            elif step.get("task") and step["task"] != "None":
                yield step["task"], step.get("options") or {}, gates

    def runs(self, whens, **flags):
        return all(ac.evaluate_when(w, {**self.custom, **flags}, ORG) is not False for w in whens)

    def only(self, task):
        found = [(i, whens) for i, (name, _, whens) in enumerate(self.steps()) if name == task]
        self.assertEqual(len(found), 1, task)
        return found[0]

    # -- images -------------------------------------------------------------------------------

    def test_pages_and_apps_name_only_images_shipped_without_the_brand(self):
        """A typo, an old name or an image only the brand ships fails here."""
        named = {}
        for root in ("force-app", "unpackaged", "templates"):
            for path in (REPO / root).rglob("*.xml"):
                if path.name.endswith((".app-meta.xml", ".flexipage-meta.xml")):
                    text = path.read_text(encoding="utf-8")
                    names = re.findall(r"\[devName:(\w+)\]|<logo>(\w+)</logo>|/file-asset/(\w+)", text)
                    for name in {n for groups in names for n in groups if n}:
                        named.setdefault(name, []).append(str(path.relative_to(REPO)))
        self.assertLessEqual(NEUTRAL, set(named), "the scan no longer sees the pages that name the brand images")
        available = {p.name.split(".")[0] for root in ("force-app", "unpackaged")
                     for p in (REPO / root).rglob("*.asset-meta.xml") if not {BRAND, BADGER} & set(p.parents)}
        self.assertEqual({n: p for n, p in named.items() if n not in available}, {})

    def test_every_neutral_image_has_a_placeholder_and_a_brand_file(self):
        self.assertEqual(assets(PLACEHOLDERS), NEUTRAL)
        self.assertLessEqual(NEUTRAL, assets(BRAND))
        for name in NEUTRAL:
            placeholder, brand = (f / "contentassets" / f"{name}.asset" for f in (PLACEHOLDERS, BRAND))
            self.assertEqual(png_size(placeholder), png_size(brand), "same size, so a page lays out the same")
            self.assertNotEqual(placeholder.read_bytes(), brand.read_bytes())
            self.assertLess(placeholder.stat().st_size, 10_000)

    def test_badger_ships_the_neutral_images_and_its_theme_needs_nothing_else(self):
        self.assertLessEqual(NEUTRAL, assets(BADGER))
        for name in NEUTRAL:
            files = [(f / "contentassets" / f"{name}.asset").read_bytes() for f in (BADGER, BRAND, PLACEHOLDERS)]
            self.assertEqual(len(set(files)), 3, name)
        square = "contentassets/RLM_Brand_Logo_Square.asset"
        self.assertEqual(png_size(BADGER / square), png_size(PLACEHOLDERS / square))
        text = "".join(p.read_text(encoding="utf-8") for p in BADGER.rglob("*-meta.xml"))
        self.assertEqual(set(re.findall(r"/file-asset/(\w+)", text)), {"RLM_Brand_Logo"})
        for tag, folder in (("defaultBrandingSet", "brandingSets"), ("activeThemeName", "lightningExperienceThemes")):
            self.assertLessEqual({(folder, n) for n in re.findall(rf"<{tag}>(\w+)</{tag}>", text)}, shipped(BADGER))
            self.assertIn(f"<{tag}>", text)

    def test_no_file_outside_badger_names_its_theme_or_logos(self):
        """Neither the names it ships now nor the ones it shipped before."""
        names = {n for _, n in shipped(BADGER)} - NEUTRAL
        self.assertIn("RLM_MFG_Badger", names)
        self.assertEqual(names & OLD_BADGER_NAMES, set())
        names |= OLD_BADGER_NAMES
        pattern = re.compile(rf"\b(?:{'|'.join(sorted(names))})\b|{OLD_BADGER_THEME}")
        found = [str(p.relative_to(REPO)) for root in ("force-app", "unpackaged", "templates")
                 for p in (REPO / root).rglob("*") if p.suffix in TEXT and BADGER not in p.parents
                 and "staticresources" not in p.parts
                 and (p.name.split(".")[0] in names or pattern.search(p.read_text(encoding="utf-8", errors="replace")))]
        self.assertEqual(found, [])

    def test_exactly_one_bundle_deploys_the_neutral_images_in_every_flag_setting(self):
        """The first file deployed under a content asset's name stays, so two bundles must never both run."""
        ships = {str(p.parent.parent.relative_to(REPO)) for root in ("force-app", "unpackaged")
                 for p in (REPO / root).rglob("*.asset-meta.xml") if p.name.split(".")[0] in NEUTRAL}
        self.assertEqual(ships, {str(f.relative_to(REPO)) for f in (BRAND, PLACEHOLDERS, BADGER)})
        steps = list(self.resolved())
        deploys = [(i, o["path"], whens) for i, (_, o, whens) in enumerate(steps) if o.get("path") in ships]
        self.assertEqual({path for _, path, _ in deploys}, ships)
        self.assertEqual(len(deploys), len(ships), "each bundle deploys once")
        first_use = min([i for i, (_, o, _) in enumerate(steps) if o.get("path") == "unpackaged/post_docgen"]
                        + [self.only("assemble_and_deploy_ux")[0]])
        self.assertLess(max(i for i, _, _ in deploys), first_use)
        names = set(re.findall(r"project__custom__(\w+)", " ".join(w for _, _, g in deploys for w in g)))
        self.assertEqual(names, {"quantumbit", "badger"}, "the logos follow the brand flags and no data flag")
        expected = {(True, False): BRAND, (False, True): BADGER, (False, False): PLACEHOLDERS}
        for quantumbit, badger, qb, mfg_core in itertools.product((False, True), repeat=4):
            flags = {"quantumbit": quantumbit, "badger": badger, "qb": qb, "mfg_core": mfg_core}
            on = [path for _, path, whens in deploys if self.runs(whens, **flags)]
            stopped = "badger-without-quantumbit" in [r["id"] for r in fr.check({**self.custom, **flags}).errors]
            with self.subTest(**flags):
                self.assertEqual(stopped, quantumbit and badger)
                if not stopped:
                    self.assertEqual(on, [str(expected[quantumbit, badger].relative_to(REPO))])

    def resolved(self):
        for task, options, whens in self.steps():
            yield task, {**((self.cci["tasks"].get(task) or {}).get("options") or {}), **options}, whens

    def test_product_images_ship_with_the_qb_data(self):
        """Product2.DisplayUrl names static resources, so they deploy under qb and before the plan."""
        available = {p.name.split(".")[0] for f in (IMAGES, REPO / "force-app/main/default")
                     for p in (f / "staticresources").glob("*.resource-meta.xml")}
        with (REPO / "datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv").open(encoding="utf-8-sig", newline="") as fh:
            named = {r["DisplayUrl"].removeprefix("/resource/") for r in csv.DictReader(fh)
                     if r["DisplayUrl"].startswith("/resource/")}
        self.assertGreater(len(named), 40)
        self.assertEqual(named - available, set())
        images, image_gate = self.only("deploy_post_qb_images")
        plan, plan_gate = self.only("insert_quantumbit_pcm_data")
        self.assertLess(images, plan)
        self.assertEqual(image_gate, plan_gate)

    def test_product_images_ship_with_the_mfg_data(self):
        images, image_gate = self.only("deploy_post_mfg_images")
        plan, plan_gate = self.only("insert_mfg_pcm_data")
        self.assertLess(images, plan)
        self.assertEqual(image_gate, plan_gate)

    def test_the_mfg_image_bundle_ships_exactly_the_images_the_mfg_products_name(self):
        """DisplayUrl is /resource/<name>, or /resource/<number>/<name> with an optional file inside an archive."""
        with (REPO / "datasets/sfdmu/mfg/en-US/mfg-pcm/Product2.csv").open(encoding="utf-8-sig", newline="") as fh:
            named = {re.sub(r"^/resource/(\d+/)?", "", r["DisplayUrl"]).rstrip("?") for r in csv.DictReader(fh)
                     if r["DisplayUrl"].startswith("/resource/")}
        self.assertGreater(len(named), 40)
        folder = MFG_IMAGES / "staticresources"
        files = [p.relative_to(folder) for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")
                 and not p.name.endswith("-meta.xml")]
        # A single image is named without its extension, a file inside an archive with it.
        self.assertEqual(sorted(str(f if len(f.parts) > 1 else f.stem) for f in files), sorted(named))
        self.assertEqual(shipped(MFG_IMAGES), {("staticresources", n.split("/")[0]) for n in named})

    # -- data and access ----------------------------------------------------------------------

    def test_the_transaction_types_load_whenever_the_settings_step_picks_one(self):
        load, load_gate = self.only("insert_qb_transactionprocessingtypes_data")
        pick, pick_gate = self.only("enable_constraints_settings")
        self.assertLess(load, pick)
        names = sorted(set(re.findall(r"project__custom__(\w+)", " ".join(load_gate + pick_gate))) | {"quantumbit"})
        for values in itertools.product((False, True), repeat=len(names)):
            flags = dict(zip(names, values))
            if self.runs(pick_gate, **flags):
                self.assertTrue(self.runs(load_gate, **flags), flags)

    def test_the_transaction_types_load_after_the_setting_that_shows_their_rule_engine(self):
        """TransactionProcessingType.RuleEngine is on the object only while enableAdvancedConfigurator is on."""
        folder = "unpackaged/post_constraints"
        settings = (REPO / folder / "settings/IndustriesConstraints.settings-meta.xml").read_text(encoding="utf-8")
        self.assertIn("<enableAdvancedConfigurator>true</enableAdvancedConfigurator>", settings)
        deploys = [i for i, (_, options, _) in enumerate(self.resolved()) if options.get("path") == folder]
        self.assertEqual(len(deploys), 1)
        self.assertGreater(self.only("insert_qb_transactionprocessingtypes_data")[0], deploys[0])

    def test_force_app_field_access_does_not_need_the_brand(self):
        """RLM_QuantumBit ships in force-app and is the only set granting the running user its Quote and Order fields."""
        self.assertTrue((REPO / "force-app/main/default/permissionsets/RLM_QuantumBit.permissionset-meta.xml").exists())
        gates = [whens for task, options, whens in self.steps() if task == "assign_permission_sets"
                 and options.get("api_names") == ["RLM_QuantumBit"]]
        self.assertEqual(gates, [()])

    def test_no_step_without_quantumbit_assigns_a_brand_permission_set(self):
        sets = {n for folder in (BRAND, SETUP_GUIDE) for kind, n in shipped(folder) if kind == "permissionsets"}
        seen, loose = set(), []
        for task, options, whens in self.steps():
            names = options.get("api_names") or []
            hits = sets & set(names if isinstance(names, list) else re.split(r"\s*,\s*", names))
            seen |= hits
            if hits and self.runs(whens, quantumbit=False):
                loose.append((task, sorted(hits)))
        self.assertIn("RLM_CALM_SObject_Access", seen)
        self.assertEqual(loose, [])

    def test_no_deployed_file_outside_the_brand_names_a_brand_component(self):
        """A theme, image, flow, permission set or page only the brand bundles ship, named by metadata
        that deploys without them. The Home page's own quantumbit patch is the one allowed place."""
        bundles = [d for d in (REPO / "unpackaged").iterdir() if d.is_dir()]
        others = [d for d in bundles if d not in (BRAND, SETUP_GUIDE)] + [REPO / "force-app"]
        only = {n for f in (BRAND, SETUP_GUIDE) for n in shipped(f)} - {n for f in others for n in shipped(f)}
        # The classic theme is named just "QuantumBit", which is also the word in labels and comments.
        names = {n for _, n in only} - {"QuantumBit"}
        self.assertIn("RLM_quantumBit_rectangle", names)
        pattern = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, names))) + r")(?![\w-])")
        gated = REPO / "templates" / "flexipages" / "patches" / "quantumbit"
        found = {}
        for root in others + [REPO / "templates"]:
            if root.name == "post_ux":  # generated for one set of flags, quantumbit among them
                continue
            for path in root.rglob("*"):
                if path.suffix in TEXT \
                        and gated not in path.parents and "staticresources" not in path.parts:
                    hits = set(pattern.findall(path.read_text(encoding="utf-8", errors="replace")))
                    if hits:
                        found[str(path.relative_to(REPO))] = sorted(hits)
        self.assertEqual(found, {})


if __name__ == "__main__":
    unittest.main()
