"""Every manufacturing metadata component's name starts with RLM_MFG_, except the ones listed here with a reason.

    python tests/test_mfg_component_names.py

Reads the manufacturing and Badger bundles under unpackaged/. No org needed.
"""
import tempfile
import unittest
from pathlib import Path

UNPACKAGED = Path(__file__).resolve().parent.parent / "unpackaged"
BUNDLES = ("post_manufacturing*", "post_mfg*", "post_badger*")
PREFIX = "RLM_MFG_"

# The platform refuses an underscore in these: "Enter an alphanumeric value with no spaces or underscores."
NO_UNDERSCORE = {"omniDataTransforms": "RLMMFG"}

# Salesforce names these: standard settings.
STANDARD = {"settings", "salesAgreementSettings"}

# The API name of an object that Salesforce did not name ends with one of these.
CUSTOM = ("__c", "__e", "__mdt", "__b", "__x")

EXCEPTIONS = {
    ("contentassets", "RLM_Brand_Logo"): "three brand bundles share the name, so that a page can name one logo",
    ("contentassets", "RLM_Brand_Logo_Square"): "as RLM_Brand_Logo",
    ("permissionsetgroups", "RLM_MFG"): "starts with the prefix and has nothing after it; no build step deploys it",
}


def components(root=UNPACKAGED):
    """{(metadata folder, name): a file} for each component. A standard object's own file and its translation are not listed: Salesforce names them."""
    found = {}
    for path in sorted(p for pattern in BUNDLES for bundle in root.glob(pattern) for p in bundle.rglob("*-meta.xml")):
        folder, name = path.parent.name, path.name.split(".")[0]
        if path.parent.parent.name in ("aura", "lwc"):
            folder, name = path.parent.parent.name, path.parent.name
        elif folder in ("quickActions", "customMetadata"):  # <Object or type>.<Name>.<kind>-meta.xml
            folder, name = f"{folder} of {name}", path.name.split(".")[-3]
        elif folder == "layouts":  # <Object>-<Name>.layout-meta.xml
            name = name.partition("-")[2]
        elif path.name.endswith((".object-meta.xml", ".objectTranslation-meta.xml")):  # <Object>, <Object>-<language>
            folder, name = path.name.split(".")[1].removesuffix("-meta"), name.partition("-")[0]
            if not name.endswith(CUSTOM):
                continue
        if folder not in STANDARD:
            found[folder, name] = path
    return found


def misnamed(found):
    return sorted(key for key in found if key not in EXCEPTIONS
                  and not key[1].startswith(NO_UNDERSCORE.get(key[0], PREFIX)))


class ManufacturingNames(unittest.TestCase):
    def test_every_component_starts_with_the_prefix(self):
        found = components()
        kinds = {folder.split(" of ")[0] for folder, _ in found}
        self.assertLessEqual({"flows", "classes", "fields", "quickActions", "aura", "staticresources",
                              "lightningExperienceThemes", "brandingSets", "omniDataTransforms"}, kinds)
        self.assertEqual(misnamed(found), [], "start the name with RLM_MFG_, or list it with the platform's reason")

    def test_no_exception_outlives_its_component(self):
        self.assertEqual(sorted(set(EXCEPTIONS) - set(components())), [])

    def test_a_name_is_read_after_its_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            for rel in ("customMetadata/RLM_MFG_T.Wrong.md", "customMetadata/RLM_MFG_T.RLM_MFG_Right.md",
                        "quickActions/Quote.Wrong.quickAction", "quickActions/Quote.RLM_MFG_Right.quickAction",
                        "layouts/Quote-Wrong.layout", "layouts/Quote-RLM_MFG_Right.layout",
                        "objects/Quote/Quote.object", "objects/Wrong__c/Wrong__c.object",
                        "objectTranslations/Quote-en_US/Quote-en_US.objectTranslation",
                        "objectTranslations/Wrong__c-en_US/Wrong__c-en_US.objectTranslation"):
                path = Path(tmp) / "post_mfg_x" / f"{rel}-meta.xml"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            found = components(Path(tmp))
        self.assertEqual(len(found), 8)
        self.assertEqual({name for _, name in misnamed(found)}, {"Wrong", "Wrong__c"})
        self.assertEqual(len(misnamed(found)), 5)

    def test_a_name_without_the_prefix_is_found(self):
        wrong = {("fields", "Category__c"): None, ("omniDataTransforms", "getContract_1"): None,
                 ("staticresources", "RLM_Logo"): None, ("flows", "MFG_AAF"): None}
        right = {("fields", "RLM_MFG_Category__c"): None, ("omniDataTransforms", "RLMMFGPriceContractExtract_1"): None}
        self.assertEqual(misnamed({**wrong, **right}), sorted(wrong))


if __name__ == "__main__":
    unittest.main()
