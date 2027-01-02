"""Offline fixtures for postman/utilities/validate_collection.py (the `postman_collection` pr_gate check).

Runs the validator on small temporary collections for each rule it enforces, and on the checked-in
collection, which must have no errors and no warnings. Stdlib only.
Run with: python tests/repo/test_validate_collection.py
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "postman" / "utilities"))
import validate_collection as vc  # noqa: E402

BASE = "{{_endpoint}}/services/data/v{{version}}"


def request(name, path, method="POST", body=None, base=BASE):
    raw = base + path
    req = {"method": method, "url": {"raw": raw}}
    if body is not None:
        req["body"] = {"mode": "raw", "raw": body}
    return {"name": name, "request": req}


def collection(items, **info):
    return {"info": {"name": "Fixture", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
                     **info},
            "item": items}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, data, text=None):
        path = Path(self.tmp.name) / "fixture.postman_collection.json"
        path.write_text(text if text is not None else json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def run_validator(self, data=None, text=None):
        validator = vc.PostmanCollectionValidator(self.write(data, text))
        # Coverage is checked against the real API viewer, which a fixture does not cover; Completeness tests it.
        validator._validate_completeness = lambda: None
        ok, stats = validator.validate()
        return ok, stats, validator.issues

    def messages(self, issues, level=None):
        return [i.message for i in issues if level is None or i.level == level]


class Structure(Fixture):
    def test_top_level_request_is_validated(self):
        _, stats, issues = self.run_validator(collection([
            request("Top: Hardcoded", "/query", body="{}", base="{{_endpoint}}/services/data/v66.0"),
            {"name": "Folder", "item": [request("Folder: Ok", "/query", body="{}")]},
        ]))
        self.assertEqual(stats["endpoints"], 2)
        hard = [i for i in issues if "Hardcoded v66.0" in i.message]
        self.assertEqual([i.folder_name for i in hard], ["(top level)"])

    def test_invalid_json_returns_full_stats(self):
        ok, stats, issues = self.run_validator(text="{not json")
        self.assertFalse(ok)
        self.assertEqual(stats["endpoints"], 0)
        self.assertEqual(stats["collection_name"], "fixture.postman_collection")
        # The report must print without a KeyError.
        with contextlib.redirect_stdout(io.StringIO()):
            vc.ValidationReport.print_collection_report(self.write(None, "{not json"), issues, stats)

    def test_export_metadata_warns(self):
        _, _, issues = self.run_validator(collection([], _exporter_id="1", _collection_link="https://example.invalid/c"))
        warnings = self.messages(issues, vc.IssueLevel.WARNING)
        self.assertTrue(any("info._exporter_id" in m for m in warnings), warnings)
        self.assertTrue(any("info._collection_link" in m for m in warnings), warnings)


class Requests(Fixture):
    def test_unquoted_variable_in_body_is_valid_json(self):
        _, _, issues = self.run_validator(collection([
            request("A: Numeric", "/x", body='{"quantity": {{qty}}, "flag": {{flag}}}'),
            request("A: Broken", "/y", body='{"quantity": }'),
        ]))
        bad = [i.endpoint_name for i in issues if i.message == "Invalid JSON in request body"]
        self.assertEqual(bad, ["A: Broken"])

    def test_lowercase_method_is_normalized(self):
        _, _, issues = self.run_validator(collection([request("A: Lower", "/x", method="post")]))
        self.assertIn("POST endpoint without request body", self.messages(issues))

    def test_missing_method_is_get(self):
        item = request("A: No Method", "/x")
        del item["request"]["method"]
        _, _, issues = self.run_validator(collection([item]))
        # A GET with no body raises nothing; a POST default would warn about the missing body.
        self.assertEqual(self.messages(issues), [])

    def test_any_hardcoded_version_is_an_error(self):
        _, _, issues = self.run_validator(collection([
            request("A: Future", "/query", method="GET", base="{{_endpoint}}/services/data/v69.0"),
            request("A: Bare", "", method="GET", base="{{_endpoint}}/services/data/v68.0"),
        ]))
        errors = self.messages(issues, vc.IssueLevel.ERROR)
        self.assertIn("Hardcoded v69.0 found; use v{{version}} instead", errors)
        self.assertIn("Hardcoded v68.0 found; use v{{version}} instead", errors)

    def test_version_variable_elsewhere_does_not_count(self):
        _, _, issues = self.run_validator(collection([
            request("A: Query Only", "/query?v={{version}}", method="GET", base="{{_endpoint}}/services/data/latest"),
        ]))
        self.assertIn("Missing /services/data/v{{version}} segment in /services/data/ URL",
                      self.messages(issues, vc.IssueLevel.ERROR))

    def test_bodyless_request(self):
        path = "/commerce/invoicing/invoice-batch-runs/{{invoiceBatchRunId}}/actions/recover"
        _, _, issues = self.run_validator(collection([request("B: Recover", path)]))
        self.assertEqual(self.messages(issues), [])
        _, _, issues = self.run_validator(collection([request("B: Recover", path, body="{}")]))
        self.assertTrue(any(m.startswith("Sends a request body, but should send none") for m in self.messages(issues)))

    def test_bodyless_request_any_body_mode(self):
        path = "/commerce/invoicing/invoice-batch-runs/{{invoiceBatchRunId}}/actions/recover"
        item = request("B: Recover", path)
        item["request"]["body"] = {"mode": "urlencoded", "urlencoded": [{"key": "a", "value": "b"}]}
        _, _, issues = self.run_validator(collection([item]))
        self.assertTrue(any(m.startswith("Sends a request body, but should send none") for m in self.messages(issues)))

    def test_raw_value_under_other_mode_warns(self):
        item = request("A: Mixed", "/x", body="{}")
        item["request"]["body"]["mode"] = "formdata"
        item["request"]["body"]["formdata"] = [{"key": "a", "value": "b"}]
        _, _, issues = self.run_validator(collection([item]))
        msgs = self.messages(issues, vc.IssueLevel.WARNING)
        self.assertTrue(any("raw value but mode 'formdata'" in m for m in msgs), msgs)
        self.assertNotIn("POST endpoint without request body", msgs)


class Completeness(Fixture):
    def test_omission_now_covered_warns(self):
        method, path = next(iter(vc.ViewerInventory.OMISSIONS))
        # Rebuild a concrete URL from the normalized path; {} becomes a variable.
        url_path = path.replace("{}", "{{id}}")
        validator = vc.PostmanCollectionValidator(self.write(collection([request("C: Covered", url_path, method=method)])))
        validator.validate()
        self.assertTrue(any("now has a request for it" in i.message and i.endpoint_name == f"{method} {path}"
                            for i in validator.issues), [i.message for i in validator.issues])


class Fix(Fixture):
    def test_fix_keeps_export_format(self):
        data = collection([
            request("Fix: Old \u2699\ufe0f", "/query?q=x", method="GET", base="{{_endpoint}}/services/data/v66.0"),
            request("Fix: Other host", "", method="GET", base="https://example.invalid/api/v1.0/items"),
        ])
        data["item"][0]["request"]["url"]["path"] = ["services", "data", "v66.0", "query"]
        path = self.write(data)
        with contextlib.redirect_stdout(io.StringIO()):
            fixed = vc.auto_fix_hardcoded_versions(path)
        self.assertEqual(fixed, 1)
        text = path.read_text(encoding="utf-8")
        self.assertFalse(text.endswith("\n"))
        self.assertIn("\u2699\ufe0f", text)  # not escaped to \\u2699
        out = json.loads(text)
        url = out["item"][0]["request"]["url"]
        self.assertEqual(url["raw"], BASE + "/query?q=x")
        self.assertEqual(url["path"], ["services", "data", "v{{version}}", "query"])
        self.assertEqual(out["item"][1]["request"]["url"]["raw"], "https://example.invalid/api/v1.0/items")
        # Everything else is byte-for-byte what json.dumps would write.
        self.assertEqual(text, json.dumps(out, indent=2, ensure_ascii=False))


class CheckedInCollection(unittest.TestCase):
    def test_no_errors_or_warnings(self):
        paths = sorted((REPO / "postman").glob("*.postman_collection.json"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(collection=path.name):
                validator = vc.PostmanCollectionValidator(path)
                ok, stats = validator.validate()
                serious = [str(i) for i in validator.issues if i.level != vc.IssueLevel.INFO]
                self.assertEqual(serious, [])
                self.assertTrue(ok)
                self.assertGreater(stats["endpoints"], 0)


if __name__ == "__main__":
    unittest.main()
