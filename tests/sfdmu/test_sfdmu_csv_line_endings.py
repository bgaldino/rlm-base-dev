#!/usr/bin/env python3
"""Does `validate_sfdmu_v5_datasets.py` find a CSV whose rows SFDMU could skip?

SFDMU 5.8.0 read 12 of 14 rows from a CSV with mixed line endings and exited 0, so a mixed file must
fail the validator (High). A last line with no line ending still loaded, so it is only Info and must not.

Run: `python tests/sfdmu/test_sfdmu_csv_line_endings.py` (offline, no org).
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
from pathlib import Path

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
harness = Harness("sfdmu csv line endings")
check = harness.equal

spec = importlib.util.spec_from_file_location("sfdmu_validator", REPO / "scripts/validate_sfdmu_v5_datasets.py")
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)

OBJECT = {"query": "SELECT Id, Name FROM Widget__c", "operation": "Upsert", "externalId": "Name"}


def findings(raw, *, override=False):
    """[(severity, message start)] of the line ending findings for one CSV, and the script's exit code."""
    with tempfile.TemporaryDirectory() as td:
        plan = Path(td) / "datasets/sfdmu/plan"
        target = plan / "objectset_source/object-set-2" if override else plan
        target.mkdir(parents=True)
        sets = [{"objects": [OBJECT]}, {"objects": [OBJECT]}] if override else [{"objects": [OBJECT]}]
        (plan / "export.json").write_text(json.dumps({"apiVersion": "68.0", "useSeparatedCSVFiles": True, "objectSets": sets}))
        if override:
            (plan / "Widget__c.csv").write_bytes(b"Id,Name\n1,a\n")
        (target / "Widget__c.csv").write_bytes(raw)
        result = V.SFDMUValidator(td).validate_dataset(plan)
        argv, sys.argv = sys.argv, ["validate", "--dataset", str(plan)]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = V.main()
        finally:
            sys.argv = argv
    return [(i.severity.value, i.message[:18]) for i in result.issues if "line ending" in i.message], code


MIXED = [("High", "Mixed line endings")]
NO_END = [("Info", "The last line has ")]


def test_mixed_endings_fail():
    check("LF rows in a CRLF file, the measured case", findings(b"Id,Name\r\n1,a\r\n2,b\n"), (MIXED, 1))
    check("CRLF rows in an LF file", findings(b"Id,Name\n1,a\r\n2,b\n"), (MIXED, 1))
    check("a lone CR among LF", findings(b"Id,Name\n1,a\r2,b\n"), (MIXED, 1))
    check("in a per-pass CSV", findings(b"Id,Name\r\n1,a\n", override=True), (MIXED, 1))


def test_one_ending_passes():
    check("LF throughout", findings(b"Id,Name\n1,a\n"), ([], 0))
    check("CRLF throughout", findings(b"Id,Name\r\n1,a\r\n"), ([], 0))
    check("a line break inside a quoted field is data", findings(b'Id,Name\r\n1,"a\nb"\r\n'), ([], 0))
    check("a doubled quote does not end the field", findings(b'Id,Name\r\n1,"a""\nb"\r\n'), ([], 0))


def test_no_ending_after_the_last_line_is_info():
    check("reported, exit 0", findings(b"Id,Name\n1,a"), (NO_END, 0))
    check("alongside a mixed file", findings(b"Id,Name\r\n1,a\n2,b"), (MIXED + NO_END, 1))


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
