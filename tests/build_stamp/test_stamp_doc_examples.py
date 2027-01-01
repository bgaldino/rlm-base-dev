"""The code blocks in docs/features/git-commit-stamping.md equal the build stamp fixtures.

Offline; PyYAML reads the feature flags of a v1 record. A block in the doc's "Record format" section
(and the payload example) that differs from its file in tests/fixtures/build_stamp/ fails here, so
the examples cannot drift.
"""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

DOC = os.path.join(ROOT, "docs", "features", "git-commit-stamping.md")
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "build_stamp")
FENCE = re.compile(r"^```(\w*)\n(.*?)\n```$", re.S | re.M)


def doc_blocks():
    with open(DOC, encoding="utf-8") as f:
        return [(lang, body) for lang, body in FENCE.findall(f.read())]


def fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read().rstrip("\n")


class StampDocExamples(unittest.TestCase):
    def test_each_fixture_is_a_block_in_the_doc(self):
        blocks = {(lang, body) for lang, body in doc_blocks()}
        for name, lang in (
            ("v1_record.md-meta.xml", "xml"),
            ("v1_row.json", "json"),
            ("v2_latest.md-meta.xml", "xml"),
            ("v2_row.json", "json"),
            ("v2_payload.json", "json"),
        ):
            with self.subTest(fixture=name):
                self.assertIn((lang, fixture(name)), blocks, f"{name} is missing from the doc or differs")

    def test_row_fixtures_parse_to_the_stamps_of_their_xml(self):
        from scripts.build_stamp import BuildStamp, record
        for xml_name, row_name in (("v1_record.md-meta.xml", "v1_row.json"),
                                   ("v2_latest.md-meta.xml", "v2_row.json")):
            with self.subTest(row=row_name):
                xml_row = record.parse_record_xml(fixture(xml_name))
                soql_row = json.loads(fixture(row_name))
                self.assertEqual(BuildStamp.from_record(soql_row).to_payload(),
                                 BuildStamp.from_record(xml_row).to_payload())

    def test_v2_payload_block_matches_the_v2_record(self):
        payload = json.loads(fixture("v2_payload.json"))
        row = json.loads(fixture("v2_row.json"))
        self.assertEqual(json.loads(row["RLM_Payload__c"]), payload)

    def test_doc_names_every_v2_field(self):
        from scripts.build_stamp.model import V2_FIELDS
        with open(DOC, encoding="utf-8") as f:
            text = f.read()
        for name in V2_FIELDS:
            with self.subTest(field=name):
                self.assertIn(f"`{name}`", text)


if __name__ == "__main__":
    unittest.main()
