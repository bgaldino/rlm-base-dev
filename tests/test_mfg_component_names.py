"""Every manufacturing metadata component's name starts with RLM_MFG_, except the ones listed here with a reason.

    python tests/test_mfg_component_names.py

Reads the manufacturing and Badger bundles under unpackaged/. No org needed.
"""
import unittest
from pathlib import Path

UNPACKAGED = Path(__file__).resolve().parent.parent / "unpackaged"
BUNDLES = ("post_manufacturing*", "post_mfg*", "post_badger*")
PREFIX = "RLM_MFG_"

# The platform refuses an underscore in these: "Enter an alphanumeric value with no spaces or underscores."
NO_UNDERSCORE = {"omniDataTransforms": "RLMMFG"}

# Salesforce names these: standard settings.
STANDARD = {"settings", "salesAgreementSettings"}

EXCEPTIONS = {
    ("contentassets", "RLM_Brand_Logo"): "three brand bundles share the name, so that a page can name one logo",
    ("contentassets", "RLM_Brand_Logo_Square"): "as RLM_Brand_Logo",
    ("permissionsetgroups", "RLM_MFG"): "starts with the prefix and has nothing after it; no build step deploys it",
    ("staticresources", "RLM_quantumBit_logo_sq"): "a copy of a QuantumBit image; no build step deploys it",
    ("staticresources", "RLM_quantum_bit_logo"): "a copy of a QuantumBit image; no build step deploys it",
    ("aura", "OpenSObject"): "not renamed yet: six flows call it",
}


def components(root=UNPACKAGED):
    """{(metadata folder, name): a file} for each component; a standard object's own file and folder are not listed."""
    found = {}
    for path in sorted(p for pattern in BUNDLES for bundle in root.glob(pattern) for p in bundle.rglob("*-meta.xml")):
        folder, name = path.parent.name, path.name.split(".")[0]
        if path.parent.parent.name in ("aura", "lwc"):
            folder, name = path.parent.parent.name, path.parent.name
        elif folder == "quickActions":  # <Object>.<Name>.quickAction-meta.xml
            name = path.name.split(".")[-3]
        elif path.name.endswith(".object-meta.xml") and not name.endswith(("__c", "__e", "__mdt", "__b", "__x")):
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
        kinds = {folder for folder, _ in found}
        self.assertLessEqual({"flows", "classes", "fields", "quickActions", "aura", "staticresources",
                              "lightningExperienceThemes", "brandingSets", "omniDataTransforms"}, kinds)
        self.assertEqual(misnamed(found), [], "start the name with RLM_MFG_, or list it with the platform's reason")

    def test_no_exception_outlives_its_component(self):
        self.assertEqual(sorted(set(EXCEPTIONS) - set(components())), [])

    def test_a_name_without_the_prefix_is_found(self):
        wrong = {("fields", "Category__c"): None, ("omniDataTransforms", "getContract_1"): None,
                 ("staticresources", "RLM_Logo"): None, ("flows", "MFG_AAF"): None}
        right = {("fields", "RLM_MFG_Category__c"): None, ("omniDataTransforms", "RLMMFGPriceContractExtract_1"): None}
        self.assertEqual(misnamed({**wrong, **right}), sorted(wrong))


if __name__ == "__main__":
    unittest.main()
