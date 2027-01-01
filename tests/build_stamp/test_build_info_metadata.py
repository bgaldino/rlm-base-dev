"""Offline checks for the RLM_Build_Info__mdt field files and page layout."""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FIELDS = ROOT / "unpackaged/post_build_support/objects/RLM_Build_Info__mdt/fields"
LAYOUT = ROOT / "templates/layouts/base/RLM_Build_Info__mdt-RLM Build Info Layout.layout-meta.xml"
NS = {"m": "http://soap.sforce.com/2006/04/metadata"}
STANDARD = {"MasterLabel", "DeveloperName", "IsProtected", "NamespacePrefix"}


def _fields():
    return {p: ET.parse(p).getroot() for p in sorted(FIELDS.glob("*.field-meta.xml"))}


def _text(root, tag):
    el = root.find(f"m:{tag}", NS)
    return (el.text or "").strip() if el is not None else ""


class BuildInfoMetadataTest(unittest.TestCase):
    def test_fields_exist(self):
        self.assertTrue(_fields())

    def test_names_follow_rule(self):
        for p, r in _fields().items():
            name = _text(r, "fullName")
            self.assertRegex(name, r"^RLM_[A-Z][A-Za-z0-9]*__c$", p.name)
            self.assertEqual(p.name, name + ".field-meta.xml")

    def test_text_fields_are_255(self):
        for p, r in _fields().items():
            if _text(r, "type") == "Text":
                self.assertEqual(_text(r, "length"), "255", p.name)

    def test_description_and_help(self):
        for p, r in _fields().items():
            self.assertTrue(_text(r, "description"), p.name)
            self.assertTrue(_text(r, "inlineHelpText"), p.name)

    def test_layout_references_existing_fields(self):
        known = {_text(r, "fullName") for r in _fields().values()} | STANDARD
        refs = {e.text for e in ET.parse(LAYOUT).getroot().iter(f"{{{NS['m']}}}field")}
        self.assertTrue(refs)
        self.assertEqual(refs - known, set())


if __name__ == "__main__":
    unittest.main()
