"""In the manufacturing and Badger bundles and templates, every metadata component's name starts with RLM_MFG_, or the reason is here.

    python tests/metadata/test_mfg_component_names.py

Reads the *-meta.xml files of the bundles under unpackaged/ that match BUNDLES, and of the folders under templates/
that match TEMPLATES. No org needed.

It does not read:
- names the build creates from data: the constraint models (datasets/constraints/mfg), the context attributes and
  tags (datasets/context_plans/mfg), and the attribute definitions and other records (datasets/sfdmu/mfg);
- the integration providers that data looks up: unpackaged/post_integrations ships them, not a manufacturing bundle;
- a manufacturing component put anywhere else, such as force-app/ or a folder of templates/ named for another feature;
- the patches under templates/, which change a page or an app that has its name already.
"""
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
UNPACKAGED = REPO / "unpackaged"
BUNDLES = ("post_manufacturing*", "post_mfg*", "post_badger*")
TEMPLATES = tuple(f"templates/{kind}/{feature}" for feature in ("mfg*", "badger*", "manufacturing*")
                  for kind in ("flexipages/standalone", "layouts", "objects", "applications/conditional"))
PREFIX = "RLM_MFG_"

# Kinds whose names the platform does not let start with PREFIX.
OTHER_PREFIX = {
    # A data mapper takes no underscore: "Enter an alphanumeric value with no spaces or underscores."
    "omniDataTransforms": "RLMMFG",
    # A script's name starts with its type: "Enter a value that starts with a letter and contains only alphanumeric
    # characters without spaces or underscores."
    "omniScripts": "RLMMFG",
    # A Lightning web component starts with a lowercase letter: "The folder name must start with a lowercase character".
    # After that an underscore is allowed; rlmMfg is how this repository's own components are written (rlmDateOnly).
    "lwc": "rlmMfg",
}

# Salesforce names these: standard settings.
STANDARD = {"settings", "salesAgreementSettings"}

# The API name of an object that Salesforce did not name ends with one of these.
CUSTOM = ("__c", "__e", "__mdt", "__b", "__x", "__kav")

# By file, so that the same name in another bundle is not excused.
EXCEPTIONS = {
    "post_badger/contentassets/RLM_Brand_Logo.asset-meta.xml":
        "three brand bundles share the name, so that a page can name one logo",
    "post_badger/contentassets/RLM_Brand_Logo_Square.asset-meta.xml": "as RLM_Brand_Logo",
    "post_manufacturing/tso_perms/permissionsetgroups/RLM_MFG.permissionsetgroup-meta.xml":
        "the name is the prefix itself, without its last underscore; no build step deploys this file",
}


def components(root=UNPACKAGED, bundles=BUNDLES):
    """{file under root: (metadata folder, name)} for each component. A standard object's own file and its
    translation are not listed: Salesforce names them."""
    found = {}
    for path in sorted(p for pattern in bundles for bundle in root.glob(pattern) for p in bundle.rglob("*-meta.xml")):
        folder, name = path.parent.name, path.name.split(".")[0]
        if path.parent.parent.name in ("aura", "lwc"):
            folder, name = path.parent.parent.name, path.parent.name
        elif folder in ("quickActions", "customMetadata"):  # <Object or type>.<Name>.<kind>-meta.xml
            folder, name = f"{folder} of {name}", path.name.split(".")[-3]
        elif path.name.endswith(".layout-meta.xml"):  # <Object>-<Name>.layout-meta.xml
            name = name.partition("-")[2]
        elif path.name.endswith((".object-meta.xml", ".objectTranslation-meta.xml")):  # <Object>, <Object>-<language>
            folder, name = path.name.split(".")[1].removesuffix("-meta"), name.partition("-")[0]
            if not name.endswith(CUSTOM):
                continue
        if folder not in STANDARD:
            found[path.relative_to(root).as_posix()] = folder, name
    return found


def misnamed(found):
    return {file: name for file, (folder, name) in found.items() if file not in EXCEPTIONS
            and not name.startswith(OTHER_PREFIX.get(folder, PREFIX))}


class ManufacturingNames(unittest.TestCase):
    def test_every_component_starts_with_the_prefix(self):
        found = components()
        kinds = {folder.split(" of ")[0] for folder, _ in found.values()}
        self.assertLessEqual({"flows", "classes", "fields", "quickActions", "aura", "staticresources",
                              "lightningExperienceThemes", "brandingSets", "omniDataTransforms"}, kinds)
        self.assertEqual(misnamed(found), {}, "start the name with RLM_MFG_, or list the file with the reason")

    def test_every_template_starts_with_the_prefix(self):
        found = components(REPO, TEMPLATES)
        self.assertIn("templates/flexipages/standalone/mfg_core/RLM_MFG_Sales_Agreement_Record_Page.flexipage-meta.xml", found)
        self.assertIn("templates/applications/conditional/mfg_rebates/RLM_MFG_Rebates.app-meta.xml", found)
        self.assertEqual(misnamed(found), {}, "start the name with RLM_MFG_")

    def test_a_template_without_the_prefix_is_found(self):
        self.assertEqual(self.wrong("templates/flexipages/standalone/mfg_core/RLM_MFG_Right.flexipage",
                                    "templates/flexipages/standalone/mfg_x/Wrong_Page.flexipage",
                                    "templates/flexipages/standalone/payments/RLM_Other.flexipage",
                                    "templates/layouts/mfg_core/Quote-Wrong.layout", "templates/layouts/mfg_core/Quote-RLM_MFG_Right.layout",
                                    "templates/objects/mfg_core/Quote/listViews/Wrong.listView", bundles=TEMPLATES),
                         (5, ["Wrong", "Wrong", "Wrong_Page"]))

    def test_no_exception_outlives_its_file(self):
        self.assertEqual(sorted(set(EXCEPTIONS) - set(components())), [])

    def wrong(self, *files, bundles=BUNDLES):
        """(components read, names refused) for these files under a root, each written without its -meta.xml."""
        with tempfile.TemporaryDirectory() as tmp:
            for rel in files:
                path = Path(tmp) / f"{rel}-meta.xml"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            found = components(Path(tmp), bundles)
        return len(found), sorted(misnamed(found).values())

    def test_a_name_is_read_after_its_object(self):
        self.assertEqual(self.wrong(*(f"post_mfg_x/{rel}" for rel in (
            "customMetadata/RLM_MFG_T.Wrong.md", "customMetadata/RLM_MFG_T.RLM_MFG_Right.md",
            "quickActions/Quote.Wrong.quickAction", "quickActions/Quote.RLM_MFG_Right.quickAction",
            "layouts/Quote-Wrong.layout", "layouts/Quote-RLM_MFG_Right.layout",
            "objects/Quote/Quote.object", "objects/Wrong__c/Wrong__c.object", "objects/Wrong__kav/Wrong__kav.object",
            "objectTranslations/Quote-en_US/Quote-en_US.objectTranslation",
            "objectTranslations/Wrong__c-en_US/Wrong__c-en_US.objectTranslation"))),
            (9, ["Wrong", "Wrong", "Wrong", "Wrong__c", "Wrong__c", "Wrong__kav"]))

    def test_a_name_without_the_prefix_is_found(self):
        self.assertEqual(self.wrong(*(f"post_mfg_x/{rel}" for rel in (
            "fields/Category__c.field", "omniDataTransforms/getContract_1.rpt", "staticresources/RLM_Logo.resource",
            "flows/MFG_AAF.flow", "fields/RLM_MFG_Category__c.field",
            "omniDataTransforms/RLMMFGPriceContractExtract_1.rpt"))),
            (6, ["Category__c", "MFG_AAF", "RLM_Logo", "getContract_1"]))

    def test_a_script_has_its_own_prefix(self):
        self.assertEqual(self.wrong("post_mfg_x/omniScripts/RLMMFGGuidedSelling_Chemicals_English_1.os",
                                    "post_mfg_x/omniScripts/GuidedSelling_RLMMFGChemicals_English_1.os",
                                    "post_mfg_x/AssessmentQuestions/RLMMFGIndustry.aq"),
                         (3, ["GuidedSelling_RLMMFGChemicals_English_1", "RLMMFGIndustry"]))

    def test_a_lightning_web_component_has_its_own_prefix(self):
        self.assertEqual(self.wrong("post_mfg_x/lwc/rlmMfgViewer/rlmMfgViewer.js", "post_mfg_x/lwc/viewer/viewer.js",
                                    "post_mfg_x/lwc/rlmViewer/rlmViewer.js", "post_mfg_x/aura/rlmMfgOld/rlmMfgOld.cmp"),
                         (4, ["rlmMfgOld", "rlmViewer", "viewer"]))

    def test_an_exception_covers_one_file(self):
        group = "permissionsetgroups/RLM_MFG.permissionsetgroup"
        self.assertEqual(self.wrong(f"post_manufacturing/tso_perms/{group}", f"post_manufacturing_core/{group}"),
                         (2, ["RLM_MFG"]))


if __name__ == "__main__":
    unittest.main()
