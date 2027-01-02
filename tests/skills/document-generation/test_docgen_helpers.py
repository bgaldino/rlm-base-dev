"""Unit tests for pure-logic helpers in the document-generation skill's scripts/.

Tests functions that don't require org access — hierarchy analysis,
depth computation, pivot detection, array root extraction, SOQL escaping,
output parsing, and token extraction.
"""
import io
import json
import os
import shlex
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

# Add docgen scripts to path: the template scripts, and the skill's folder with the ODT scripts
REPO = Path(__file__).resolve().parent.parent.parent.parent
SKILL_SCRIPTS = REPO / "skills" / "document-generation" / "scripts"
sys.path.insert(0, str(SKILL_SCRIPTS))

from _soql import soql_escape
from docgen_template_generate import build_dgp_body


# ─── soql_escape ────────────────────────────────────────────────────────────

class TestSoqlEscape:
    def test_plain_string(self):
        assert soql_escape("RLMQuoteProposalExtract") == "RLMQuoteProposalExtract"

    def test_single_quote(self):
        assert soql_escape("O'Brien") == "O\\'Brien"

    def test_multiple_quotes(self):
        assert soql_escape("it's a 'test'") == "it\\'s a \\'test\\'"

    def test_backslash(self):
        assert soql_escape("path\\name") == "path\\\\name"

    def test_combined(self):
        assert soql_escape("it's\\here") == "it\\'s\\\\here"

    def test_empty_string(self):
        assert soql_escape("") == ""

    def test_line_breaks(self):
        assert soql_escape("a\nb\rc") == "a\\nb\\rc"

    def test_non_string(self):
        assert soql_escape(123) == "123"

    def test_salesforce_id(self):
        assert soql_escape("0jIO40000004VGZMA2") == "0jIO40000004VGZMA2"


# ─── docgen_template_generate — DGP payload contract ───────────────────────

class TestDocumentGenerationPayload:
    RECORD_ID = "0Q0000000000001AAA"
    TEMPLATE_ID = "2dt000000000001AAA"
    CONTENT_VERSION_ID = "068000000000001AAA"

    def test_context_service_uses_plain_parent_entity_id(self):
        body = build_dgp_body(
            self.RECORD_ID,
            self.TEMPLATE_ID,
            title='A "quoted" proposal',
            mapping_method="ContextService",
            template_name="Proposal",
            template_content_version_id=self.CONTENT_VERSION_ID,
        )

        assert body["DocGenAdditionalInputType"] == "ContextService"
        assert body["DocGenAdditionalInput"] == self.RECORD_ID
        assert "DataRaptorInput" not in body
        assert json.loads(body["RequestText"]) == {
            "keepIntermediate": True,
            "title": 'A "quoted" proposal',
            "templateContentVersionId": self.CONTENT_VERSION_ID,
        }

    def test_odt_uses_dataraptor_input_not_context_service_fields(self):
        body = build_dgp_body(
            self.RECORD_ID,
            self.TEMPLATE_ID,
            generate_only=True,
            mapping_method="OmniDataTransform",
        )

        assert body["Type"] == "Generate"
        assert json.loads(body["DataRaptorInput"]) == {"Id": self.RECORD_ID}
        assert "DocGenAdditionalInputType" not in body
        assert "DocGenAdditionalInput" not in body


# ─── docgen_inspect_hierarchy — pure functions ──────────────────────────────

from docgen_odt_inspect_hierarchy import (
    classify_items,
    build_hierarchy_tree,
    compute_depth,
    get_output_array_root,
    find_pivot_path,
    _deeper_oqs_are_many_to_one,
    validate_depth_uniformity,
)


class TestClassifyItems:
    def test_separates_queries_from_mappings(self):
        items = [
            {"InputObjectName": "Quote", "InputObjectQuerySequence": 1,
             "OutputFieldName": "Quote"},
            {"InputFieldName": "Quote:Name", "OutputFieldName": "QuoteName"},
        ]
        oqs, fms = classify_items(items)
        assert len(oqs) == 1
        assert len(fms) == 1
        assert oqs[0]["InputObjectName"] == "Quote"

    def test_item_without_sequence_is_mapping(self):
        items = [
            {"InputObjectName": "Quote", "OutputFieldName": "Quote"},
        ]
        oqs, fms = classify_items(items)
        assert len(oqs) == 0
        assert len(fms) == 1


class TestBuildHierarchyTree:
    def test_simple_tree(self):
        oqs = [
            {"OutputFieldName": "Root", "InputObjectName": "Quote"},
            {"OutputFieldName": "Root:Child", "InputObjectName": "QLI"},
        ]
        tree = build_hierarchy_tree(oqs)
        assert "Root" in tree
        assert "Child" in tree["Root"]
        assert tree["Root"]["__item__"]["InputObjectName"] == "Quote"
        assert tree["Root"]["Child"]["__item__"]["InputObjectName"] == "QLI"

    def test_deep_nesting(self):
        oqs = [
            {"OutputFieldName": "A:B:C", "InputObjectName": "Obj"},
        ]
        tree = build_hierarchy_tree(oqs)
        assert "A" in tree
        assert "B" in tree["A"]
        assert "C" in tree["A"]["B"]


class TestComputeDepth:
    def test_root_depth(self):
        oqs = [{"OutputFieldName": "Quote"}]
        assert compute_depth("Quote:Name", oqs) == 1

    def test_child_depth(self):
        oqs = [
            {"OutputFieldName": "Quote"},
            {"OutputFieldName": "Quote:QLI"},
        ]
        assert compute_depth("Quote:QLI:ProductName", oqs) == 2

    def test_grandchild_depth(self):
        oqs = [
            {"OutputFieldName": "Quote"},
            {"OutputFieldName": "Quote:QLI"},
            {"OutputFieldName": "Quote:QLI:Product"},
        ]
        assert compute_depth("Quote:QLI:Product:Name", oqs) == 3

    def test_no_match_returns_zero(self):
        oqs = [{"OutputFieldName": "Other"}]
        assert compute_depth("Quote:Name", oqs) == 0

    def test_partial_match_uses_deepest(self):
        oqs = [
            {"OutputFieldName": "Quote"},
            {"OutputFieldName": "Quote:QLI"},
        ]
        assert compute_depth("Quote:QLI:Product:Name", oqs) == 2


class TestGetOutputArrayRoot:
    def test_two_parts(self):
        assert get_output_array_root("Grant:ProductName") == "Grant"

    def test_three_parts(self):
        assert get_output_array_root("Line:CQL:ProductName") == "Line:CQL"

    def test_single_part(self):
        assert get_output_array_root("TopLevel") == "TopLevel"

    def test_four_parts(self):
        assert get_output_array_root("Line:CQL:CQL2:Name") == "Line:CQL:CQL2"


class TestFindPivotPath:
    def test_common_prefix(self):
        oqs = [
            {"OutputFieldName": "Quote"},
            {"OutputFieldName": "Quote:QLI"},
            {"OutputFieldName": "Quote:QLI:Product"},
        ]
        mappings = [
            {"input": "Quote:QLI:ProductName", "depth": 2},
            {"input": "Quote:QLI:Product:Name", "depth": 3},
        ]
        assert find_pivot_path(mappings, oqs) == "Quote:QLI"

    def test_no_common_prefix(self):
        oqs = [
            {"OutputFieldName": "A"},
            {"OutputFieldName": "B"},
        ]
        mappings = [
            {"input": "A:Field", "depth": 1},
            {"input": "B:Field", "depth": 1},
        ]
        assert find_pivot_path(mappings, oqs) is None

    def test_empty_mappings(self):
        assert find_pivot_path([], []) is None


class TestDeeperOqsAreManyToOne:
    def test_fk_lookup_is_safe(self):
        oqs = [
            {"OutputFieldName": "Quote:QLI"},
            {"OutputFieldName": "Quote:QLI:Product"},
        ]
        mappings = [
            {"input": "Quote:QLI:Name", "depth": 2},
            {"input": "Quote:QLI:Product:Name", "depth": 3},
        ]
        oqs[1]["FilterValue"] = "Quote:QLI:Product2Id"
        assert _deeper_oqs_are_many_to_one("Quote:QLI", mappings, oqs) is True

    def test_child_of_is_dangerous(self):
        oqs = [
            {"OutputFieldName": "Quote:QLI"},
            {"OutputFieldName": "Quote:QLI:Grant"},
        ]
        mappings = [
            {"input": "Quote:QLI:Name", "depth": 2},
            {"input": "Quote:QLI:Grant:Qty", "depth": 3},
        ]
        oqs[1]["FilterValue"] = "Quote:QLI:Id"
        assert _deeper_oqs_are_many_to_one("Quote:QLI", mappings, oqs) is False

    def test_mixed_fk_and_child_of(self):
        oqs = [
            {"OutputFieldName": "Quote:QLI"},
            {"OutputFieldName": "Quote:QLI:Product"},
            {"OutputFieldName": "Quote:QLI:Grant"},
        ]
        mappings = [
            {"input": "Quote:QLI:Name", "depth": 2},
            {"input": "Quote:QLI:Product:Name", "depth": 3},
            {"input": "Quote:QLI:Grant:Qty", "depth": 3},
        ]
        oqs[1]["FilterValue"] = "Quote:QLI:Product2Id"
        oqs[2]["FilterValue"] = "Quote:QLI:Id"
        assert _deeper_oqs_are_many_to_one("Quote:QLI", mappings, oqs) is False

    def test_no_deeper_oqs_is_safe(self):
        oqs = [{"OutputFieldName": "Quote:QLI"}]
        mappings = [{"input": "Quote:QLI:Name", "depth": 2}]
        assert _deeper_oqs_are_many_to_one("Quote:QLI", mappings, oqs) is True


class TestValidateDepthUniformity:
    def test_uniform_depth_no_violations(self):
        oqs = [
            {"OutputFieldName": "Quote"},
            {"OutputFieldName": "Quote:QLI"},
        ]
        fms = [
            {"InputFieldName": "Quote:QLI:Name", "OutputFieldName": "Line:Name"},
            {"InputFieldName": "Quote:QLI:Qty", "OutputFieldName": "Line:Qty"},
        ]
        violations = validate_depth_uniformity(fms, oqs)
        assert violations == []

    def test_mixed_depth_with_child_of_high_severity(self):
        oqs = [
            {"OutputFieldName": "Quote"},
            {"OutputFieldName": "Quote:QLI"},
            {"OutputFieldName": "Quote:QLI:Grant"},
        ]
        oqs[2]["FilterValue"] = "Quote:QLI:Id"
        fms = [
            {"InputFieldName": "Quote:QLI:Name", "OutputFieldName": "Items:Name"},
            {"InputFieldName": "Quote:QLI:Grant:Qty", "OutputFieldName": "Items:GrantQty"},
        ]
        violations = validate_depth_uniformity(fms, oqs)
        assert len(violations) == 1
        assert violations[0]["severity"] == "high"
        assert violations[0]["array_root"] == "Items"

    def test_mixed_depth_with_fk_low_severity(self):
        oqs = [
            {"OutputFieldName": "Quote"},
            {"OutputFieldName": "Quote:QLI"},
            {"OutputFieldName": "Quote:QLI:Product"},
        ]
        oqs[2]["FilterValue"] = "Quote:QLI:Product2Id"
        fms = [
            {"InputFieldName": "Quote:QLI:Name", "OutputFieldName": "Items:Name"},
            {"InputFieldName": "Quote:QLI:Product:SKU", "OutputFieldName": "Items:SKU"},
        ]
        violations = validate_depth_uniformity(fms, oqs)
        assert len(violations) == 1
        assert violations[0]["severity"] == "low"


# ─── docgen_execute_odt — pure functions ────────────────────────────────────

from docgen_odt_execute import count_arrays, filter_fields


class TestCountArrays:
    def test_list_of_dicts(self):
        data = [{"Name": "A", "Items": [{"x": 1}, {"x": 2}]}]
        counts = count_arrays(data)
        assert counts["(root)"] == 1
        assert "Items" in counts

    def test_empty_list(self):
        counts = count_arrays([])
        assert counts == {"(root)": 0}

    def test_list_of_non_dicts(self):
        counts = count_arrays(["a", "b", "c"])
        assert counts == {"(root)": 3}

    def test_dict_input(self):
        data = {"Items": [1, 2, 3], "Name": "Test"}
        counts = count_arrays(data)
        assert counts == {"Items": 3}


class TestFilterFields:
    def test_filters_dict(self):
        data = {"a": 1, "b": 2, "c": 3}
        assert filter_fields(data, {"a", "c"}) == {"a": 1, "c": 3}

    def test_filters_list_of_dicts(self):
        data = [{"a": 1, "b": 2}, {"a": 3, "b": 4}]
        result = filter_fields(data, {"a"})
        assert result == [{"a": 1}, {"a": 3}]

    def test_non_dict_list_items_skipped(self):
        data = ["string", {"a": 1}]
        result = filter_fields(data, {"a"})
        assert result == [{"a": 1}]

    def test_scalar_passthrough(self):
        assert filter_fields(42, {"a"}) == 42


# ---------------------------------------------------------------------------
# document-generation: _odt_cli.py (the org option, the parser, the check before the first org call)
# ---------------------------------------------------------------------------
import _odt_cli


class TestOdtArgumentParser:
    @staticmethod
    def parser(required=True):
        parser = _odt_cli.OdtArgumentParser(description="Text.\n\n  kept as written", prog="tool")
        parser.add_argument("odt")
        parser.add_argument("--target-org", action=_odt_cli.OneOrg, required=required)
        return parser

    def refused(self, capsys, *words, required=True):
        with pytest.raises(SystemExit) as stopped:
            self.parser(required).parse_args(list(words))
        assert stopped.value.code == 2
        return capsys.readouterr().err

    def test_one_org(self):
        assert self.parser().parse_args(["x", "--target-org", "o"]).target_org == "o"

    @pytest.mark.parametrize("required", [True, False])
    @pytest.mark.parametrize("words", [["--org", "o"], ["--org=o"], ["--target-org", "o", "--org", "p"]])
    def test_old_option_gives_one_line_with_the_new_name(self, capsys, words, required):
        err = self.refused(capsys, "x", *words, required=required)
        assert err == "ERROR: --org is now --target-org; give the org with --target-org\n"

    def test_old_option_from_the_command_line(self, capsys, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["tool", "x", "--org", "o"])
        with pytest.raises(SystemExit) as stopped:
            self.parser().parse_args()
        assert stopped.value.code == 2
        assert "--target-org" in capsys.readouterr().err

    @pytest.mark.parametrize("words", [["--target-org", "o", "--target-org", "p"], ["--target-org=o", "--target-org=o"]])
    def test_second_org(self, capsys, words):
        assert "--target-org is given more than once" in self.refused(capsys, "x", *words)

    @pytest.mark.parametrize("blank", ["", "  "])
    def test_blank_org(self, capsys, blank):
        assert "--target-org is blank" in self.refused(capsys, "x", "--target-org", blank)

    @pytest.mark.parametrize("char", ["\n", "\t", "\0"])
    def test_control_character(self, capsys, char):
        err = self.refused(capsys, "x", "--target-org", f"first{char}second")
        assert err.startswith("tool: error: --target-org holds a control character") and err.count("\n") == 1
        assert "first" not in err and "second" not in err

    def test_no_org(self, capsys):
        assert "--target-org" in self.refused(capsys, "x")
        assert self.parser(required=False).parse_args(["x"]).target_org is None

    def test_short_form_is_refused(self, capsys):
        self.refused(capsys, "x", "--target", "o")

    def test_help_keeps_the_text(self):
        assert "\n  kept as written" in self.parser().format_help()


class TestCheckOrg:
    @pytest.fixture
    def sf(self, monkeypatch):
        """A stand-in for `sf`: `sf.ends` is its exit code or the error it raises, `sf.calls` how it was started."""
        state = SimpleNamespace(calls=[], ends=0)

        def run(command, **options):
            state.calls.append((command, options))
            if isinstance(state.ends, Exception):
                raise state.ends
            return SimpleNamespace(returncode=state.ends, stdout=None, stderr=None)

        monkeypatch.setattr(_odt_cli.shutil, "which", lambda name: f"/bin/{name}")
        monkeypatch.setattr(_odt_cli.subprocess, "run", run)
        return state

    @staticmethod
    def refused(capsys):
        with pytest.raises(SystemExit) as stopped:
            _odt_cli.check_org("my  org")
        out, err = capsys.readouterr()
        assert (stopped.value.code, out) == (2, "")
        return err

    def test_readable_org(self, capsys, sf):
        _odt_cli.check_org("my  org")
        assert capsys.readouterr() == ("", "Org: my  org\n")
        (command, options), = sf.calls
        assert command == ["sf", "data", "query", "-q", "SELECT Id FROM Organization LIMIT 1",
                           "--target-org", "my  org", "--json"]
        assert options["timeout"] == 120
        assert options["stdin"] == subprocess.DEVNULL
        assert options["stdout"] == options["stderr"] == subprocess.DEVNULL

    def test_no_sf(self, capsys, sf, monkeypatch):
        monkeypatch.setattr(_odt_cli.shutil, "which", lambda name: None)
        assert "not on PATH" in self.refused(capsys)
        assert sf.calls == []

    @pytest.mark.parametrize("ends", [1, OSError("bad interpreter"), subprocess.TimeoutExpired("sf", 120)])
    def test_unreadable_org_gives_one_fixed_line(self, capsys, sf, ends):
        sf.ends = ends
        assert self.refused(capsys) == ("ERROR: the org cannot be read with the Salesforce CLI; check the name and the "
                                        "sign-in: my  org\n")


QUERY_FAILED = "ERROR: a query to the org failed, or its answer could not be read\n"


MISSING = object()


def whole(rows, status=0, **result):
    """What `sf data query --json` prints for a query of which these are all the rows. `result` changes a key of the
    answer's result, or leaves it out when the value is MISSING."""
    result = {"records": rows, "totalSize": len(rows), "done": True, **result}
    return json.dumps({"status": status, "result": {key: value for key, value in result.items() if value is not MISSING}})


# One row, and an answer that does not say in the CLI's own form that this is all of them.
NOT_KNOWN_TO_BE_ALL = [{"totalSize": True}, {"totalSize": 1.0}, {"totalSize": "1"}, {"totalSize": MISSING},
                       {"status": False}, {"status": 0.0}, {"status": 1}, {"done": MISSING}, {"done": 1}]


class TestRunQuery:
    @pytest.fixture
    def answer(self, monkeypatch):
        """Ask one query of a stand-in `sf` that prints `stdout`, or that raises it."""
        def ask(stdout, code=0):
            def run(command, **options):
                assert command == ["sf", "data", "query", "-q", "SELECT Id FROM X", "--target-org", "o", "--json"]
                if isinstance(stdout, Exception):
                    raise stdout
                return SimpleNamespace(returncode=code, stdout=stdout, stderr="MARKER")
            monkeypatch.setattr(_odt_cli.subprocess, "run", run)
            return _odt_cli.run_query("SELECT Id FROM X", "o")
        return ask

    @pytest.mark.parametrize("records", [[], [{"Id": "1"}, {"Id": "2"}]])
    def test_records(self, answer, capsys, records):
        assert answer(whole(records)) == records
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize("stdout", [
        OSError("MARKER"), UnicodeDecodeError("utf-8", b"MARKER", 0, 1, "MARKER"), "", "MARKER", "null", '["MARKER"]',
        '{"status": 0}', '{"status": 0, "result": "MARKER"}', '{"status": 0, "result": {"records": null}}',
        whole(["MARKER"]), whole([]).replace('"status": 0, ', ""),
    ])
    def test_unreadable_answer(self, answer, capsys, stdout):
        assert answer(stdout) is None
        assert capsys.readouterr() == ("", QUERY_FAILED)

    @pytest.mark.parametrize("stdout, code", [
        (whole([{"Id": "1"}]), 1), (whole([{"Id": "1"}]), 9), (whole([]), 9),
        (whole([{"Id": "1"}], done=False), 0), (whole([{"Id": "1"}], done="true"), 0), (whole([{"Id": "1"}], done=None), 0),
        (whole([{"Id": "1"}], totalSize=2), 0), (whole([], totalSize=1), 0), (whole([{"Id": "1"}], totalSize=None), 0),
        (whole([], totalSize=False), 0), *((whole([{"Id": "1"}], **parts), 0) for parts in NOT_KNOWN_TO_BE_ALL),
    ])
    def test_rows_that_may_not_be_all(self, answer, capsys, stdout, code):
        assert answer(stdout, code) is None
        assert capsys.readouterr() == ("", QUERY_FAILED)

    @pytest.mark.parametrize("name, shown", [
        ("INVALID_FIELD", " (INVALID_FIELD)"), ("NoOrgFound", " (NoOrgFound)"), ("", ""), (None, ""), (["MARKER"], ""),
        ("MARKER@example.com", ""), ("MARKER one", ""), ("MARKER\n", ""), ("MARKER-1", ""), ("MARK\u00c9R", ""),
        ("N" * 80, f" ({'N' * 80})"), ("N" * 81, ""), ("7MARKER", ""), ("0jI000000000001AAA", ""), ("a0B000000000001", ""),
    ])
    def test_failed_query_shows_the_plain_code_alone(self, answer, capsys, name, shown):
        refused = {"status": 1, "name": name, "message": "MARKER for the org", "data": "MARKER"}
        assert answer(json.dumps(refused), code=1) is None
        assert capsys.readouterr() == ("", f"{QUERY_FAILED[:-1]}{shown}\n")


class TestRefusalDetail:
    @pytest.mark.parametrize("refusals, shown", [
        ([{"errorCode": "INVALID_FIELD", "fields": ["Foo__c"]}], " (INVALID_FIELD, fields: Foo__c)"),
        ([{"errorCode": "INVALID_FIELD", "fields": []}], " (INVALID_FIELD)"),
        ([{"errorCode": "INVALID_FIELD"}], " (INVALID_FIELD)"),
        ([{"fields": ["Foo__c", "Name"]}], " (fields: Foo__c, Name)"),
        ([{"errorCode": "A", "fields": ["B"]}, {"errorCode": "C"}], " (A, fields: B; C)"),
        ([{"errorCode": "A"}, {}, {"errorCode": "C"}], " (A; C)"),
    ])
    def test_code_and_fields_without_the_message(self, refusals, shown):
        answer = [{**refusal, "message": "MARKER for the org", "extendedErrorDetails": "MARKER"} for refusal in refusals]
        assert _odt_cli.refusal_detail(answer) == shown

    @pytest.mark.parametrize("odd", ["MARKER one", "MARKER\n", "MARKER/x", "MARKER@example.com", "MARKER-1", "MARK\u00c9R",
                                     "", None, 7, ["MARKER"], {"MARKER": 1}])
    def test_code_or_field_that_is_no_plain_identifier(self, odd):
        assert _odt_cli.refusal_detail([{"errorCode": odd, "fields": ["Foo__c"]}]) == " (fields: Foo__c)"
        assert _odt_cli.refusal_detail([{"errorCode": "A", "fields": [odd, "Foo__c", odd]}]) == " (A, fields: Foo__c)"
        assert _odt_cli.refusal_detail([{"errorCode": odd, "fields": [odd]}]) == ""

    @pytest.mark.parametrize("answer", [
        None, "MARKER", 7, [], ["MARKER"], [["MARKER"]], [None], {"errorCode": "MARKER", "fields": ["MARKER"]},
        [{"fields": "MARKER"}], [{"fields": {"MARKER": 1}}], [{"message": "MARKER"}],
    ])
    def test_answer_that_is_no_refusal_list(self, answer):
        assert _odt_cli.refusal_detail(answer) == ""

    @pytest.mark.parametrize("code, shown", [
        ("A" * 60, True), ("A" * 61, False), ("A" * 40000, False), ("E2_BIG", True), ("7A", False), ("_A", False),
        ("Not_Found", False), ("notFound", False)])
    def test_code_form(self, code, shown):
        assert _odt_cli.refusal_detail([{"errorCode": code, "fields": ["Name"]}]) == (
            f" ({code}, fields: Name)" if shown else " (fields: Name)")

    @pytest.mark.parametrize("field, shown", [
        ("F" * 80, True), ("F" * 81, False), ("7Field", False), ("_Field", False),
        ("a0B000000000001", False), ("a0B000000000001AAA", False), ("001000000000001AAA", False),
        ("OutputFieldName", True), ("OmniDataTransforms", True), ("Field_000000001", True), ("Line0000000001__c", True),
        ("Field_000000000001", True),
        ("a0B00000000001", True), ("a0B0000000000011", True)])
    def test_field_form(self, field, shown):
        assert _odt_cli.refusal_detail([{"errorCode": "A", "fields": [field]}]) == (f" (A, fields: {field})" if shown else " (A)")

    def test_first_three_refusals_and_first_five_fields(self):
        answer = [{"errorCode": f"E{n}", "fields": [f"F{n}{k}" for k in range(1, 7)]} for n in range(1, 5)]
        assert _odt_cli.refusal_detail(answer) == (
            " (E1, fields: F11, F12, F13, F14, F15; E2, fields: F21, F22, F23, F24, F25;"
            " E3, fields: F31, F32, F33, F34, F35)")


# ---------------------------------------------------------------------------
# document-generation: the reading ODT scripts, each started as a command with a stand-in `sf` alone on PATH
# ---------------------------------------------------------------------------
STAND_IN_SF = """#!{python}
import json, os, sys
with open(os.environ["SF_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if os.environ["SF_REFUSES"]:
    print(json.dumps({{"status": 1, "message": "No authorization information found"}}))
    sys.exit(1)
query = sys.argv[sys.argv.index("-q") + 1]
for part, rows in json.loads(os.environ["SF_ROWS"]).items():
    if part in query:
        break
else:
    rows = []
if rows is None:
    print(json.dumps({{"status": 1, "name": "INVALID_FIELD", "message": "MARKER for the org o", "stack": "MARKER"}}))
    print("MARKER on stderr", file=sys.stderr)
    sys.exit(1)
print(json.dumps({{"status": 0, "result": {{"records": rows, "totalSize": len(rows), "done": True}}}}))
"""


@pytest.fixture
def start(tmp_path):
    """Start a script of the skill; gives its exit code, stdout, stderr and the calls that `sf` got."""
    folder = tmp_path / "bin"
    folder.mkdir()
    log = tmp_path / "calls"

    def run(script, *words, rows=None, sf=True, refuses=False):
        tool = folder / "sf"
        tool.unlink(missing_ok=True)
        if sf:
            tool.write_text(STAND_IN_SF.format(python=sys.executable))
            tool.chmod(0o755)
        log.write_text("")
        (tmp_path / "spec.json").write_text(json.dumps(SPEC))
        env = {**os.environ, "PATH": str(folder), "SF_LOG": str(log), "SF_REFUSES": "1" if refuses else "",
               "SF_ROWS": json.dumps({"FROM Organization": [{"Id": "00D000000000001AAA"}], **(rows or {})})}
        done = subprocess.run([sys.executable, str(SKILL_SCRIPTS / script), *words],
                              capture_output=True, text=True, env=env, cwd=tmp_path)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return SimpleNamespace(code=done.returncode, out=done.stdout, err=done.stderr, calls=calls)

    return run


MAPPER = {"Id": "0jI000000000001AAA", "Name": "A", "Type": "Extract", "IsActive": True,
          "InputType": "JSON", "OutputType": "JSON"}
# Every field that one of the readers asks for: the org gives each, as null when it is empty.
NO_VALUES = dict.fromkeys(["Name", "InputObjectName", "InputFieldName", "OutputFieldName", "OutputObjectName",
                           "InputObjectQuerySequence", "OutputCreationSequence", "FilterOperator", "FilterValue",
                           "FilterGroup", "FormulaExpression", "FormulaConverted", "FormulaResultPath", "OutputFieldFormat"])
QUERY_ITEM = {**NO_VALUES, "Id": "0jJ000000000001AAA", "InputObjectName": "Quote", "InputFieldName": "Id", "OutputFieldName": "Quote",
              "OutputObjectName": "json", "InputObjectQuerySequence": 1, "FilterGroup": 0, "FilterValue": "Id"}
FIELD_ITEM = {**NO_VALUES, "Id": "0jJ000000000002AAA", "InputFieldName": "Quote:Name", "OutputFieldName": "Title:Name",
              "OutputObjectName": "json", "OutputCreationSequence": 1}

READERS = {
    "docgen_odt_compare.py": ["A", "B"],
    "docgen_odt_inspect_hierarchy.py": ["A"],
    "docgen_odt_validate.py": ["A"],
}


SPEC = {"odt": {"Name": "Made", "Type": "Extract"},
        "items": [{"type": "field_mapping", "OutputFieldName": f"Field{n}", "OutputCreationSequence": 1}
                  for n in range(1, 6)]}
# The words each script needs besides the org, for the refusals that all of them share. `start` writes spec.json.
ODT_SCRIPTS = {
    **READERS,
    "docgen_odt_create.py": ["spec.json"],
    "docgen_odt_execute.py": ["A", "--record-id", "0Q0000000000001AAA"],
}


@pytest.mark.parametrize("script", sorted(ODT_SCRIPTS))
class TestScriptsRefuse:
    @pytest.mark.parametrize("words, says", [
        (["--org", "o"], "--org is now --target-org"),
        (["--target-org", "o", "--target-org", "p"], "--target-org is given more than once"),
        (["--target-org", ""], "--target-org is blank"),
        (["--target-org", "o\np"], "--target-org holds a control character"),
        ([], "--target-org"),
    ])
    def test_wrong_org_option_reaches_no_org(self, start, script, words, says):
        ran = start(script, *ODT_SCRIPTS[script], *words)
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert says in ran.err

    def test_no_sf(self, start, script):
        ran = start(script, *ODT_SCRIPTS[script], "--target-org", "o", sf=False)
        assert (ran.code, ran.out) == (2, "")
        assert "not on PATH" in ran.err and ran.err.count("\n") == 1

    def test_unreadable_org_gets_one_call(self, start, script):
        ran = start(script, *ODT_SCRIPTS[script], "--target-org", "o", refuses=True)
        assert (ran.code, ran.out, len(ran.calls)) == (2, "", 1)
        assert "FROM Organization" in ran.calls[0][3]
        assert ran.err == ("ERROR: the org cannot be read with the Salesforce CLI; check the name and the "
                           "sign-in: o\n")


@pytest.mark.parametrize("script", sorted(READERS))
class TestReadersFail:
    def test_mapper_the_org_does_not_hold(self, start, script):
        ran = start(script, *READERS[script], "--target-org", "o")
        assert ran.code == 1
        assert "ODT 'A' not found" in ran.err

    @pytest.mark.parametrize("mappers, items", [(None, []), ([MAPPER], None)])
    def test_failed_query_prints_nothing_the_cli_answered(self, start, script, mappers, items):
        ran = start(script, *READERS[script], "--target-org", "o",
                    rows={"FROM OmniDataTransformItem": items, "FROM OmniDataTransform ": mappers})
        assert ran.code == 1
        assert ran.err.startswith(f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n")
        assert "MARKER" not in ran.out + ran.err

    @pytest.mark.parametrize("mappers, items", [
        ([{}], []), ([{"Id": MAPPER["Id"], "Name": "A"}], []), ([MAPPER], [{}]), ([MAPPER], [{"Id": QUERY_ITEM["Id"]}]),
        ([MAPPER], [QUERY_ITEM, {key: value for key, value in FIELD_ITEM.items() if key != "OutputFieldName"}])])
    def test_row_without_a_field_that_was_asked_for(self, start, script, mappers, items):
        ran = start(script, *READERS[script], "--target-org", "o",
                    rows={"FROM OmniDataTransformItem": items, "FROM OmniDataTransform ": mappers})
        assert ran.code == 1
        assert set(ran.err.splitlines()) == {"Org: o", QUERY_FAILED[:-1]}
        assert not any(verdict in ran.out for verdict in ("equivalent", "No errors", "uniform"))

    @pytest.mark.parametrize("value", [5, 0, True, False, ["Quote:Id"], {"a": 1}])
    def test_filter_value_that_is_neither_text_nor_null(self, start, script, value):
        items = [QUERY_ITEM, {**TestInspectOutcome.CHILD, "FilterValue": value}, FIELD_ITEM, TestInspectOutcome.DEEPER]
        ran = start(script, *READERS[script], "--target-org", "o",
                    rows={"FROM OmniDataTransformItem": items, "FROM OmniDataTransform ": [MAPPER]})
        assert ran.code == 1
        assert set(ran.err.splitlines()) == {"Org: o", QUERY_FAILED[:-1]}
        assert not any(verdict in ran.out for verdict in ("equivalent", "No errors", "uniform", "likely safe"))

    def test_mapper_id_is_escaped_in_the_item_query(self, start, script):
        ran = start(script, *READERS[script], "--target-org", "o", rows={"FROM OmniDataTransform ": [{**MAPPER, "Id": "0jI'x"}]})
        queries = [call[3] for call in ran.calls if "FROM OmniDataTransformItem" in call[3]]
        assert queries and all("OmniDataTransformationId = '0jI\\'x' " in query for query in queries)


def _names_the_org_once(ran):
    """The pre-flight is the first call, every call names the org, and `Org:` is on stderr once."""
    assert "FROM Organization" in ran.calls[0][3]
    assert all(call[call.index("--target-org") + 1] == "o" for call in ran.calls)
    return ran.err == "Org: o\n" and "Org: o" not in ran.out


class TestCompareOutcome:
    def compare(self, start, second_items, first_items=(QUERY_ITEM, FIELD_ITEM), twice=False):
        again = [{**QUERY_ITEM, "Id": "0jJ000000000009AAA"}] if twice else []
        mapper_b = {**MAPPER, "Id": "0jI000000000002AAA", "Name": "B"}
        return start("docgen_odt_compare.py", "A", "B", "--target-org", "o", rows={
            "Name = 'A'": [MAPPER], "Name = 'B'": [mapper_b],
            f"= '{MAPPER['Id']}'": [*first_items, *again], f"= '{mapper_b['Id']}'": [*second_items, *again]})

    def test_equivalent(self, start):
        ran = self.compare(start, [QUERY_ITEM, FIELD_ITEM])
        assert ran.code == 0 and _names_the_org_once(ran)
        assert "equivalent" in ran.out

    def test_one_item_differs(self, start):
        ran = self.compare(start, [QUERY_ITEM, {**FIELD_ITEM, "OutputFieldFormat": "Integer"}])
        assert ran.code == 1 and _names_the_org_once(ran)
        assert "1 difference(s) found" in ran.out

    def test_duplicates_in_both_mappers_are_reported(self, start):
        ran = self.compare(start, [QUERY_ITEM, FIELD_ITEM], twice=True)
        assert ran.code == 1 and _names_the_org_once(ran)
        assert "--- Duplicate Items (2) ---" in ran.out and "2 difference(s) found" in ran.out

    def test_items_that_differ_only_in_the_filter_value_are_two_items(self, start):
        other = {**QUERY_ITEM, "Id": "0jJ000000000003AAA", "FilterValue": "'Active'"}
        ran = self.compare(start, [QUERY_ITEM, other], first_items=[QUERY_ITEM, other])
        assert ran.code == 0 and "equivalent" in ran.out and "Duplicate" not in ran.out
        ran = self.compare(start, [other], first_items=[QUERY_ITEM])
        assert ran.code == 1 and "2 difference(s) found" in ran.out

    def test_failed_mapper_query_is_not_called_not_found(self, start):
        failed = start("docgen_odt_compare.py", "A", "B", "--target-org", "o", rows={"FROM OmniDataTransform ": None})
        empty = start("docgen_odt_compare.py", "A", "B", "--target-org", "o", rows={"FROM OmniDataTransform ": []})
        assert (failed.code, failed.out, failed.err) == (1, "", f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n")
        assert (empty.code, empty.err) == (1, "Org: o\nERROR: ODT 'A' not found\n")


class TestValidateOutcome:
    @staticmethod
    def validate(start, items, **mapper):
        return start("docgen_odt_validate.py", "A", "--target-org", "o", rows={
            "FROM OmniDataTransformItem": items, "FROM OmniDataTransform ": [{**MAPPER, **mapper}]})

    def test_clean(self, start):
        ran = self.validate(start, [QUERY_ITEM, FIELD_ITEM])
        assert ran.code == 0 and _names_the_org_once(ran)
        assert "No errors found" in ran.out

    def test_warning_alone(self, start):
        ran = self.validate(start, [QUERY_ITEM, FIELD_ITEM], IsActive=False)
        assert ran.code == 0
        assert "1 warning(s)" in ran.out

    def test_duplicate_object_query_is_an_error(self, start):
        ran = self.validate(start, [QUERY_ITEM, {**QUERY_ITEM, "Id": "0jJ000000000003AAA"}, FIELD_ITEM])
        assert ran.code == 1 and _names_the_org_once(ran)
        assert "1 error(s)" in ran.out and "Duplicate object query" in ran.out and "2 copies" in ran.out

    def test_no_filter_value_and_the_text_none_are_no_duplicates(self, start):
        ran = self.validate(start, [{**QUERY_ITEM, "FilterValue": None},
                                    {**QUERY_ITEM, "Id": "0jJ000000000003AAA", "FilterValue": "None"}, FIELD_ITEM])
        assert (ran.code, ran.err) == (0, "Org: o\n")
        assert "1 warning(s)" in ran.out and "Bare literal FilterValue 'None'" in ran.out

    def test_item_without_its_converted_formula(self, start):
        item = {key: value for key, value in FIELD_ITEM.items() if key != "FormulaConverted"}
        ran = self.validate(start, [QUERY_ITEM, item])
        assert (ran.code, ran.err) == (1, f"Org: o\n{QUERY_FAILED}")
        assert "No errors" not in ran.out

    def test_one_item_in_error(self, start):
        ran = self.validate(start, [QUERY_ITEM, {**FIELD_ITEM, "InputFieldName": "Quote.Name"}])
        assert ran.code == 1 and _names_the_org_once(ran)
        assert "1 error(s)" in ran.out

    def test_failed_mapper_query_is_not_called_not_found(self, start):
        failed = start("docgen_odt_validate.py", "A", "--target-org", "o", rows={"FROM OmniDataTransform ": None})
        empty = start("docgen_odt_validate.py", "A", "--target-org", "o", rows={"FROM OmniDataTransform ": []})
        assert (failed.code, failed.out, failed.err) == (1, "", f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n")
        assert (empty.code, empty.err) == (1, "Org: o\nERROR: ODT 'A' not found\n")


class TestInspectOutcome:
    # A child query joined on the parent's Id: a parent without children gives phantom entries.
    CHILD = {**QUERY_ITEM, "Id": "0jJ000000000003AAA", "InputObjectName": "QuoteLineItem",
             "OutputFieldName": "Quote:Line", "InputObjectQuerySequence": 2, "FilterValue": "Quote:Id"}
    DEEPER = {**FIELD_ITEM, "Id": "0jJ000000000004AAA", "InputFieldName": "Quote:Line:Name",
              "OutputFieldName": "Title:Line"}

    @staticmethod
    def inspect(start, items, *words):
        return start("docgen_odt_inspect_hierarchy.py", "A", "--target-org", "o", *words, rows={
            "FROM OmniDataTransformItem": items, "FROM OmniDataTransform ": [MAPPER]})

    @pytest.mark.parametrize("words", [[], ["--validate-only"], ["--json"]])
    def test_high_violation_and_clean(self, start, words):
        clean = self.inspect(start, [QUERY_ITEM, self.CHILD, FIELD_ITEM], *words)
        mixed = self.inspect(start, [QUERY_ITEM, self.CHILD, FIELD_ITEM, self.DEEPER], *words)
        assert (clean.code, mixed.code) == (0, 1)
        assert _names_the_org_once(clean) and _names_the_org_once(mixed)
        if words == ["--json"]:
            assert json.loads(clean.out)["violations"] == []
            assert [v["severity"] for v in json.loads(mixed.out)["violations"]] == ["high"]

    @pytest.mark.parametrize("words", [[], ["--validate-only"]])
    @pytest.mark.parametrize("value", [None, ""])
    def test_deeper_query_without_a_filter_is_not_called_likely_safe(self, start, value, words):
        ran = self.inspect(start, [QUERY_ITEM, {**self.CHILD, "FilterValue": value}, FIELD_ITEM, self.DEEPER], *words)
        assert ran.code == 0 and "1 LOW" in ran.out and "likely safe" not in ran.out
        assert "Safe unless the\n  child join is actually one-to-many" in ran.out

    @pytest.mark.parametrize("words", [[], ["--validate-only"], ["--json"]])
    def test_object_query_without_an_output_path(self, start, words):
        ran = self.inspect(start, [QUERY_ITEM, {**self.CHILD, "OutputFieldName": None}, FIELD_ITEM], *words)
        assert (ran.code, ran.err) == (0, "Org: o\n")
        if words == ["--json"]:
            assert [query["path"] for query in json.loads(ran.out)["object_queries"]] == ["Quote", None]
        elif not words:
            assert "?  (Seq 2: QuoteLineItem" in ran.out

    def test_failed_mapper_query_is_not_called_not_found(self, start):
        failed = start("docgen_odt_inspect_hierarchy.py", "A", "--target-org", "o", rows={"FROM OmniDataTransform ": None})
        empty = start("docgen_odt_inspect_hierarchy.py", "A", "--target-org", "o", rows={"FROM OmniDataTransform ": []})
        assert (failed.code, failed.out, failed.err) == (1, "", f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n")
        assert (empty.code, empty.err) == (1, "Org: o\nERROR: ODT 'A' not found\n")


# ---------------------------------------------------------------------------
# document-generation: docgen_odt_create.py, run in this process with a stand-in for `subprocess.run`
# ---------------------------------------------------------------------------
import docgen_odt_create

NEW = json.dumps({"id": "0jJ000000000009AAA", "success": True, "errors": []})
REFUSED = json.dumps([{"errorCode": "INVALID_FIELD", "fields": ["Foo__c"], "message": "MARKER for the org o"}])
# A refusal as (answer, what a failure line shows of it): a code or a field that is no plain identifier is left out.
REFUSALS = [
    (REFUSED, " (INVALID_FIELD, fields: Foo__c)"),
    *((json.dumps([{"errorCode": odd, "fields": ["Foo__c", odd], "message": "MARKER"}]), " (fields: Foo__c)")
      for odd in ("MARKER one", "MARKER\n", "MARKER/x")),
    (json.dumps([*json.loads(REFUSED), {"errorCode": "SECOND"}]), " (INVALID_FIELD, fields: Foo__c; SECOND)"),
]

CHECK_FIRST = ": it may exist, so check the org before running again"
NOT_SHOWN = f"the answer does not show a new record{CHECK_FIRST}"
NOT_READ = f"no answer that can be read{CHECK_FIRST}"
LIKE_A_RECORD = "the Salesforce CLI reported a failure, but its answer looks like a created record"
MAY_EXIST, NAMED = f"{LIKE_A_RECORD}{CHECK_FIRST}", f"{LIKE_A_RECORD} with the id 0jJ000000000009AAA{CHECK_FIRST}"
# An answer that is no proof of a new record, and what the failure line says of it.
NO_PROOF = [
    *((json.dumps({"id": "0jJ000000000009AAA", "success": odd}), NOT_SHOWN) for odd in ("false", "true", 1, ["MARKER"])),
    *((json.dumps({"id": odd, "success": True}), NOT_SHOWN) for odd in (
        7, 123456789012345, ["0jJ000000000009AAA"], " " * 18, "0jJ00000000009A\n", "0jJ00000000000_AAA",
        "0jJ0000000009AAA", "0jJ000000000009AAA\n", "MARKER")),
    ((1, NEW), NAMED), ((9, NEW), NAMED), ((1, '{"id": null, "success": true}'), MAY_EXIST),
    ((1, '{"id": "MARKER", "success": true}'), MAY_EXIST), ("MARKER", NOT_READ), ("", NOT_READ),
    ((1, '{"id": "0jJ000000000009AAA", "success": false}'), NOT_SHOWN), ((1, "{}"), NOT_SHOWN),
    *(((1, json.dumps(odd)), NOT_SHOWN) for odd in (  # a list that is no refusal
        [], ["MARKER"], [{"errorCode": " "}], [{"errorCode": 7}], [{"message": "MARKER"}],
        [*json.loads(REFUSED), "MARKER"], [*json.loads(REFUSED), {"errorCode": ""}],
        [{"message": "MARKER"}, *json.loads(REFUSED)])),
    (REFUSED, "the org refused it (INVALID_FIELD, fields: Foo__c)"),
]


@pytest.fixture
def script(monkeypatch, capsys, tmp_path):
    """Run a script's main(). Each `sf api request` takes the next of `posts`, a text or an error to raise; a query of
    the formulas or of the mapper gives `rows`, or fails when that is None; `result` changes that query's result."""
    def run(module, *words, posts=(), rows=(), **result):
        calls, left = [], list(posts)

        def sf(command, **options):
            calls.append(command)
            if command[1:3] == ["data", "query"]:
                if "FROM Organization" in command[4] or rows is not None:
                    return SimpleNamespace(returncode=0, stderr="", stdout=whole(list(rows or []), **result))
                return SimpleNamespace(returncode=1, stderr="MARKER", stdout=json.dumps(
                    {"status": 1, "name": "INVALID_FIELD", "message": "MARKER"}))
            body = Path(command[command.index("--body") + 1][1:]).read_text()
            calls[-1] = [*command, json.loads(body)]
            answer = left.pop(0)
            if isinstance(answer, Exception):
                raise answer
            code, stdout = answer if isinstance(answer, tuple) else (0, answer)
            return SimpleNamespace(returncode=code, stdout=stdout, stderr="MARKER")

        monkeypatch.setattr(_odt_cli.shutil, "which", lambda name: f"/bin/{name}")
        monkeypatch.setattr(subprocess, "run", sf)
        monkeypatch.setattr(sys, "argv", [module.__name__, *map(str, words)])
        monkeypatch.chdir(tmp_path)
        code = 0
        try:
            module.main()
        except SystemExit as stopped:
            code = stopped.code or 0
        out, err = capsys.readouterr()
        sent = [call[-1] for call in calls if call[1] == "api"]
        return SimpleNamespace(code=code, out=out, err=err, calls=calls, sent=sent, unused=left)

    return run


class TestCreate:
    @pytest.fixture
    def create(self, script, tmp_path):
        def run(*words, spec=SPEC, **answers):
            (tmp_path / "spec.json").write_text(spec if isinstance(spec, str) else json.dumps(spec))
            return script(docgen_odt_create, *(words or ["spec.json", "--target-org", "o"]), **answers)
        return run

    @pytest.mark.parametrize("spec, says", [
        ("{", "not JSON"), ([], "'odt' key"), (7, "'odt' key"), ({"items": []}, "'odt' key"), ({"odt": None}, "'odt' key"),
        ({"odt": {"Type": "Extract"}}, "needs a Name"), ({"odt": {"Name": " ", "Type": "Extract"}}, "needs a Name"),
        ({"odt": {"Name": "Made"}}, "needs a Type"), ({**SPEC, "items": ["x"]}, "'items'"), ({**SPEC, "items": {}}, "'items'"),
        ({**SPEC, "items": [{}, {"OmniDataTransformationId": "0jI000000000002AAA"}]}, "item 2 sets OmniDataTransformationId"),
        ({**SPEC, "items": [{"omnidatatransformationid": "0jI000000000002AAA"}]}, "item 1 sets OmniDataTransformationId"),
    ])
    @pytest.mark.parametrize("words", [["--target-org", "o"], ["--dry-run"]])
    def test_spec_that_cannot_be_used(self, create, spec, says, words):
        ran = create("spec.json", *words, spec=spec)
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert ran.err.startswith("ERROR: ") and says in ran.err and ran.err.count("\n") == 1

    def test_missing_spec(self, create):
        ran = create("other.json", "--target-org", "o")
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert "other.json" in ran.err and ran.err.count("\n") == 1

    def test_no_org(self, create):
        ran = create("spec.json")
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert ran.err == "ERROR: give the org with --target-org (or use --dry-run)\n"

    def test_help_names_the_read_back(self, create):
        ran = create("--help")
        assert (ran.code, ran.calls) == (0, [])
        assert "docgen_odt_validate.py" in ran.out

    @pytest.mark.parametrize("words", [["spec.json", "--dry-run"], ["--example", "extract"], ["--example", "transform"]])
    def test_runs_without_an_org(self, create, words):
        ran = create(*words)
        assert (ran.code, ran.calls, ran.err) == (0, [], "")

    @pytest.mark.parametrize("answer", [
        OSError("MARKER"), "", "MARKER", "null", '"MARKER"', "[]", (1, REFUSED), REFUSED, "{}", '{"success": true}',
        '{"success": true, "id": null}', '{"success": true, "id": ""}', '{"success": false, "errors": ["MARKER"]}', '{"id": "MARKER", "success": false}',
    ])
    def test_header_that_was_not_created_sends_no_item(self, create, answer):
        ran = create(posts=[answer, *[NEW] * 5])
        assert (ran.code, len(ran.sent)) == (1, 1)
        assert ran.err.startswith("Org: o\nERROR: creating the ODT is not proven, and no item was sent: ")
        assert ran.err.count("\n") == 2
        assert "MARKER" not in ran.out + ran.err

    @pytest.mark.parametrize("answer, shown", REFUSALS)
    def test_refusal_shows_its_code_and_fields_alone(self, create, answer, shown):
        ran = create(posts=[(1, answer)])
        assert (ran.code, len(ran.sent)) == (1, 1)
        assert ran.err == ("Org: o\nERROR: creating the ODT is not proven, and no item was sent: "
                           f"the org refused it{shown}\n")
        assert "MARKER" not in ran.out

        ran = create(spec={**SPEC, "items": SPEC["items"][:1]}, posts=[NEW, (1, answer)])
        assert (ran.code, len(ran.sent), ran.err) == (1, 2, "Org: o\n")
        assert (f"  [1/1] ✗ Field1 — creating the item is not proven: the org refused it{shown}\n\n"
                "Done: 0 created, 1 failed\n") in ran.out
        assert "MARKER" not in ran.out

    @pytest.mark.parametrize("answer, why", NO_PROOF)
    def test_answer_that_is_no_proof_of_a_new_record(self, create, answer, why):
        ran = create(posts=[answer, NEW])
        assert (ran.code, len(ran.sent), ran.out) == (1, 1, "Creating ODT: Made (Type=Extract)\n")
        assert ran.err == f"Org: o\nERROR: creating the ODT is not proven, and no item was sent: {why}\n"

        ran = create(spec={**SPEC, "items": SPEC["items"][:2]}, posts=[NEW, answer, NEW])
        assert (ran.code, len(ran.sent), ran.err) == (1, 3, "Org: o\n")
        assert f"  [1/2] ✗ Field1 — creating the item is not proven: {why}\n" in ran.out
        assert ran.out.endswith("\nDone: 1 created, 1 failed\n")

    def test_id_of_15_characters(self, create):
        ran = create(posts=[NEW.replace("AAA", "")] * 6)
        assert (ran.code, ran.unused) == (0, [])
        assert "\nDone: 5 created, 0 failed\n" in ran.out

    def test_failed_items_are_counted_and_the_loop_goes_on(self, create):
        ran = create(posts=[NEW, NEW, (1, REFUSED), "", FileNotFoundError("MARKER"), NEW])
        assert (ran.code, ran.unused) == (1, [])
        assert [body["OutputFieldName"] for body in ran.sent[1:]] == [f"Field{n}" for n in range(1, 6)]
        assert "\nDone: 2 created, 3 failed\n" in ran.out
        assert [line.strip() for line in ran.out.splitlines() if "✗" in line] == [
            "[2/5] ✗ Field2 — creating the item is not proven: the org refused it (INVALID_FIELD, fields: Foo__c)",
            f"[3/5] ✗ Field3 — creating the item is not proven: {NOT_READ}",
            "[4/5] ✗ Field4 — creating the item is not proven: the Salesforce CLI could not be started"]
        assert "MARKER" not in ran.out + ran.err

    def test_only_a_cli_that_is_not_found_has_sent_nothing(self, create):
        for error in (OSError("MARKER"), PermissionError("MARKER"), BrokenPipeError("MARKER")):
            ran = create(posts=[error])
            assert (ran.code, len(ran.sent)) == (1, 1) and "could not be started" not in ran.err and "MARKER" not in ran.err
            assert ran.err.endswith(f"{CHECK_FIRST}\n")

    def test_filter_value_that_is_no_text_is_sent_without_a_warning(self, create):
        items = [{"type": "object_query", "InputFieldName": "Total", "OutputFieldName": f"Query{n}", "FilterValue": value}
                 for n, value in enumerate([5, "Draft"], 1)]
        ran = create(spec={**SPEC, "items": items}, posts=[NEW] * 3)
        assert (ran.code, ran.unused) == (0, [])
        assert [body["FilterValue"] for body in ran.sent[1:]] == [5, "Draft"]
        assert "\nDone: 2 created, 0 failed\n" in ran.out
        assert ran.err.count("WARNING") == 1 and "FilterValue 'Draft' on 'Query2'" in ran.err

    def test_all_created(self, create):
        ran = create(posts=[NEW.replace("jJ", "jI"), *[NEW] * 5])
        assert (ran.code, ran.unused, ran.err) == (0, [], "Org: o\n")
        assert "FROM Organization" in ran.calls[0][4]
        assert all(body["OmniDataTransformationId"] == "0jI000000000009AAA" for body in ran.sent[1:])
        assert "\nDone: 5 created, 0 failed\n" in ran.out
        validate = SKILL_SCRIPTS / "docgen_odt_validate.py"
        assert f"python3 {shlex.quote(str(validate))} 0jI000000000009AAA --target-org <the same org>" in ran.out

    @pytest.mark.parametrize("rows, says", [
        ([{"FormulaConverted": "x"}], None), (None, f"{QUERY_FAILED[:-1]} (INVALID_FIELD)\n"),
        ([{"FormulaConverted": None, "FormulaResultPath": "Lines", "FormulaExpression": "ODD(1)"}], "Lines: ODD(1)")])
    def test_formula_check(self, create, rows, says):
        spec = {**SPEC, "items": [{"type": "formula", "OutputFieldName": "Formula"}]}
        ran = create(spec=spec, posts=[NEW, NEW], rows=rows)
        assert ran.code == 0
        assert ("WARNING" in ran.out) == bool(rows and not rows[0]["FormulaConverted"])
        assert (says or "") in ran.out + ran.err
        assert "MARKER" not in ran.out + ran.err


class TestExecute:
    EXTRACT, TRANSFORM = {"Id": "1", "Type": "Extract"}, {"Id": "2", "Type": "Transform"}
    RECORD = ("A", "--record-id", "0Q0000000000001AAA", "--target-org", "o")

    @pytest.fixture
    def execute(self, script):
        import docgen_odt_execute
        self.default = docgen_odt_execute.execute_odt.__defaults__[0]
        return lambda *words, **answers: script(docgen_odt_execute, *(words or self.RECORD), **answers)

    @pytest.mark.parametrize("text, says", [(None, "missing"), ("{", "not JSON")])
    def test_input_file_that_cannot_be_used(self, execute, tmp_path, text, says):
        if text is not None:
            (tmp_path / "in.json").write_text(text)
        ran = execute("A", "--input", "in.json", "--target-org", "o")
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert says in ran.err and ran.err.count("\n") == 1

    @pytest.mark.parametrize("rows", [[EXTRACT], [TRANSFORM], [EXTRACT, TRANSFORM]])
    def test_runnable_types(self, execute, rows):
        ran = execute(rows=rows, posts=['{"Title": "T"}'])
        assert (ran.code, ran.sent, ran.err) == (0, [{"Id": "0Q0000000000001AAA"}], "Org: o\n")
        assert "FROM Organization" in ran.calls[0][4] and "Name = 'A'" in ran.calls[1][4]
        assert "Title: T" in ran.out

    def test_empty_input_path_is_no_record_id(self, execute):
        ran = execute("A", "--input", "", "--target-org", "o", rows=[self.TRANSFORM], posts=["{}"])
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert ran.err == "ERROR: the input file is missing or cannot be read: \n"

    def test_name_is_escaped_in_the_type_query(self, execute):
        ran = execute("O'B\\", *self.RECORD[1:], rows=[self.EXTRACT], posts=["{}"])
        assert ran.code == 0
        assert ran.calls[1][4].endswith(" WHERE Name = 'O\\'B\\\\'")

    def test_input_file_is_the_body(self, execute, tmp_path):
        (tmp_path / "in.json").write_text('{"a": [1]}')
        ran = execute("A", "--input", "in.json", "--target-org", "o", "--json", rows=[self.TRANSFORM], posts=["[1]"])
        assert (ran.code, ran.sent, json.loads(ran.out)) == (0, [{"a": [1]}], [1])

    @pytest.mark.parametrize("kind", ["Load", "extract", "Turbo Extract", "", None])
    def test_another_type_is_not_run(self, execute, kind):
        ran = execute(rows=[self.EXTRACT, {"Id": "3", "Type": kind}])
        assert (ran.code, ran.sent, ran.out) == (2, [], "")
        assert ran.err == "Org: o\nERROR: ODT 'A' has a type other than Extract or Transform, so it was not run\n"

    @pytest.mark.parametrize("rows, says", [
        ([], "ERROR: ODT 'A' not found\n"), (None, f"{QUERY_FAILED[:-1]} (INVALID_FIELD)\n"),
        ([{"Id": "3"}], "ERROR: the type of ODT 'A' could not be told, so it was not run\n"),
        ([EXTRACT, {"Id": "3"}, {"Id": "4", "Type": "Load"}],
         "ERROR: the type of ODT 'A' could not be told, so it was not run\n")])
    def test_type_not_known_is_not_run(self, execute, rows, says):
        ran = execute(rows=rows)
        assert (ran.code, ran.sent, ran.out, ran.err) == (1, [], "", f"Org: o\n{says}")

    @pytest.mark.parametrize("answer", [
        "[]", '[{"errorCode": "A"}, {"Name": "B"}]', '["errorCode"]', '{"errorCode": "A"}', "7", '[{"errorCode": null}]',
        '[{"errorCode": ""}]', '[{"errorCode": 7}]', '[{"errorCode": "A"}, {"errorCode": null}]'])
    def test_answer_that_is_no_refusal_list_is_a_result(self, execute, answer):
        ran = execute(*self.RECORD, "--json", rows=[self.EXTRACT], posts=[answer])
        assert (ran.code, json.loads(ran.out), ran.err) == (0, json.loads(answer), "Org: o\n")

    @pytest.mark.parametrize("words, version", [([], None), (["--api-version", "v67.0"], "v67.0"), (["--api-version", "67.0"], "v67.0")])
    def test_path(self, execute, words, version):
        ran = execute("A b/c?d#\u00e9'%", *self.RECORD[1:], *words, rows=[self.EXTRACT], posts=["{}"])
        assert ran.code == 0
        assert f"/services/data/{version or self.default}/omnistudio/dataraptor/A%20b%2Fc%3Fd%23%C3%A9%27%25" in ran.calls[-1]

    def test_api_version_with_and_without_the_v_is_one_path(self, execute):
        paths = []
        for version in ("68.0", "v68.0"):
            ran = execute(*self.RECORD, "--api-version", version, rows=[self.EXTRACT], posts=["{}"])
            assert ran.code == 0
            paths.append([word for word in ran.calls[-1] if isinstance(word, str) and word.startswith("/services/data/")])
        assert paths == [["/services/data/v68.0/omnistudio/dataraptor/A"]] * 2

    @pytest.mark.parametrize("version", ["", "v68", "68", "vv68.0", "68x0", "v68.0/x", "v68.0?x", "v68.0\n", "v168.0", "v68.00", "V68.0", "v\u0666\u0668.0"])
    def test_api_version_of_another_form(self, execute, version):
        ran = execute(*self.RECORD, "--api-version", version)
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert ran.err == f"ERROR: --api-version is two digits, a dot and one digit, such as {self.default}\n"

    @pytest.mark.parametrize("result", [{"totalSize": 2}, {"totalSize": 2, "done": False}, *NOT_KNOWN_TO_BE_ALL])
    def test_a_type_query_without_all_its_rows_runs_nothing(self, execute, result):
        ran = execute(rows=[self.EXTRACT], posts=["{}"], **result)
        assert (ran.code, ran.sent, ran.out, ran.err) == (1, [], "", f"Org: o\n{QUERY_FAILED}")

    @pytest.mark.parametrize("answer, says", [
        *(((1, text), f"the call that runs the ODT failed{shown}") for text, shown in REFUSALS),
        *(((1, text), "the call that runs the ODT failed") for text in ("MARKER", "", '{"errorCode": "MARKER"}')),
        *((text, f"the call that runs the ODT failed{shown}") for text, shown in REFUSALS[:-1]),
        ('[{"errorCode": "A"}, {"errorCode": "B", "message": "MARKER"}]', "the call that runs the ODT failed (A; B)"),
        ("MARKER", "the ODT's answer is not JSON"), ("", "the ODT's answer is not JSON"), ("null", "the ODT answered null"),
        (OSError("MARKER"), "the Salesforce CLI could not be started")])
    @pytest.mark.parametrize("words", [[], ["--json"]])
    def test_failed_call_gives_one_fixed_line(self, execute, answer, says, words):
        ran = execute(*self.RECORD, *words, rows=[self.EXTRACT], posts=[answer])
        assert (ran.code, len(ran.sent), ran.out, ran.err) == (1, 1, "", f"Org: o\nERROR: {says}\n")


# ---------------------------------------------------------------------------
# document-generation: docgen_template_build.py, which uses python-docx and no org
# ---------------------------------------------------------------------------
BUILD = "docgen_template_build.py"
# Every kind of element, and every option that takes something from python-docx.
LAYOUT = {"page": {"margin_inches": 0.5}, "elements": [
    {"type": "spacer"}, {"type": "page_break"}, {"type": "heading", "text": "T", "alignment": "right"},
    {"type": "paragraph", "text": "{{A}}", "bold": True, "size_pt": 11, "color": "#0070D2", "alignment": "center"},
    {"type": "image", "path": "logo.png", "width_inches": 2, "alignment": "left"},
    {"type": "table", "columns": 2, "header": ["a", "b"], "rows": [["{{A}}", "{{B}}"]]}]}


@pytest.fixture
def build(start, tmp_path, monkeypatch):
    """Start the script with a `docx` package that cannot be imported, or with one of mocks."""
    def run(*words, package=False):
        folder = tmp_path / "packages"
        for name, text in {
            "__init__": "from unittest.mock import MagicMock\nDocument = MagicMock()\n"
                        "Document.return_value.sections = [MagicMock()]\n"
                        + ("Document.side_effect = Exception('MARKER')\n" if package == "refuses" else "") if package else "raise ImportError('MARKER')\n",
            "shared": "from unittest.mock import MagicMock\nInches, Pt, RGBColor = MagicMock(), MagicMock(), MagicMock()\n",
            "enum/__init__": "", "enum/text": "from unittest.mock import MagicMock\nWD_ALIGN_PARAGRAPH = MagicMock()\n",
        }.items():
            path = folder / "docx" / f"{name}.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        (tmp_path / "layout.json").write_text(json.dumps(LAYOUT))
        monkeypatch.setenv("PYTHONPATH", str(folder))
        monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")  # a cached mock would outlive a rewrite in the same second
        return start(BUILD, *words)

    return run


class TestTemplateBuild:
    WORK = [["create", "layout.json", "-o", "new.docx"], ["replace", "a.docx", "--tokens", '{"A": "B"}'],
            ["audit", "a.docx"]]

    @pytest.mark.parametrize("words", [["--help"], ["create", "--help"], ["--example"]])
    def test_needs_no_package_to_say_what_it_does(self, build, words):
        ran = build(*words)
        assert (ran.code, ran.err, ran.calls) == (0, "", [])
        assert ran.out

    def test_help_gives_the_exit_codes_and_the_org_access(self, build):
        out = build("--help").out
        assert "Exit codes: 0 " in out and "\nOrg access: none.\n" in out and "scripts/docgen_template_build.py" in out

    @pytest.mark.parametrize("words", WORK)
    def test_missing_package_gives_one_line(self, build, words):
        ran = build(*words)
        assert (ran.code, ran.out, ran.err.count("\n")) == (2, "", 1)
        assert ran.err.startswith("ERROR: ") and "python-docx" in ran.err and "MARKER" not in ran.err
        assert str(SKILL_SCRIPTS / "requirements.txt") in ran.err

    @pytest.mark.parametrize("words, says", list(zip(WORK, ["Created: new.docx", "Replaced 0 ", "Auditing: a.docx"])))
    def test_each_command_finds_the_names_it_takes_from_the_package(self, build, words, says):
        ran = build(*words, package=True)
        assert (ran.code, ran.err) == (0, "")
        assert says in ran.out

    def test_no_command(self, build):
        ran = build()
        assert (ran.code, ran.out) == (2, "")
        assert ran.err.endswith("error: give a command: create, replace or audit (or use --example)\n")

    @pytest.mark.parametrize("words, says", [
        (["create", "no.json", "-o", "new.docx"], "the layout file is missing or cannot be read: no.json"),
        (["create", ".", "-o", "new.docx"], "the layout file is missing or cannot be read: ."),
        (["create", "text.json", "-o", "new.docx"], "the layout file is not JSON: text.json"),
        (["create", "bytes.json", "-o", "new.docx"], "the layout file is not JSON: bytes.json"),
        (["replace", "a.docx", "--tokens", "{A"], "the value of --tokens is not JSON"),
        (["create", "list.json", "-o", "new.docx"], "the layout file is not a JSON object: list.json"),
        (["replace", "a.docx", "--tokens", "[]"], "the value of --tokens is not a JSON object"),
        (["replace", "a.docx", "--tokens", "{}"], "the .docx file is missing or cannot be read: a.docx"),
        (["audit", "a.docx"], "the .docx file is missing or cannot be read: a.docx")])
    def test_bad_input_gives_one_line(self, build, tmp_path, words, says):
        (tmp_path / "text.json").write_text("{MARKER")
        (tmp_path / "bytes.json").write_bytes(b"\xff")
        (tmp_path / "list.json").write_text("[]")
        ran = build(*words, package="refuses")
        assert (ran.code, ran.out, ran.err) == (2, "", f"ERROR: {says}\n")


# ---------------------------------------------------------------------------
# document-generation: docgen_template_extract_tokens.py, alone and compared with a Transform mapper
# ---------------------------------------------------------------------------
EXTRACT_TOKENS = "docgen_template_extract_tokens.py"
OUTPUT = {"OutputFieldName": "Title", "OutputObjectName": "json", "FormulaExpression": None}


@pytest.fixture
def tokens(start, tmp_path):
    """Start the script on a template that holds {{Title}} and {{#Lines}}{{/Lines}}."""
    def run(*words, mappers=(MAPPER,), items=(OUTPUT,), **options):
        paragraphs = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in ("{{Title}}", "{{#Lines}}{{/Lines}}"))
        with zipfile.ZipFile(tmp_path / "a.docx", "w") as made:
            made.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
                                               f'2006/main"><w:body>{paragraphs}</w:body></w:document>')
        rows = {"FROM OmniDataTransformItem": items, "FROM OmniDataTransform ": mappers}
        return start(EXTRACT_TOKENS, "a.docx", *words, rows=rows, **options)

    return run


class TestTemplateExtractTokens:
    COMPARE = ["--validate-transform", "A", "--target-org", "o"]
    FAILED = f"Org: o\n{QUERY_FAILED}"

    def test_help_gives_the_exit_codes_and_the_org_access(self, start):
        ran = start(EXTRACT_TOKENS, "--help")
        assert (ran.code, ran.err, ran.calls) == (0, "", [])
        assert "Exit codes: 0 " in ran.out and "\nOrg access: reads.\n" in ran.out and "--target-org dev-scratch" in ran.out

    def test_needs_no_org_and_no_cli(self, tokens):
        ran = tokens(sf=False)
        assert (ran.code, ran.err, ran.calls) == (0, "", [])
        assert "Total unique tokens: 3" in ran.out
        ran = tokens("--json", sf=False)
        assert (ran.code, ran.err, json.loads(ran.out)["all"]) == (0, "", ["Title", "#Lines", "/Lines"])

    @pytest.mark.parametrize("words, says", [
        (["--org", "o"], "ERROR: --org is now --target-org"),
        (["--org=o"], "ERROR: --org is now --target-org"),
        (["--target-org", "o", "--target-org", "p"], "--target-org is given more than once"),
        (["--target-org", ""], "--target-org is blank"),
        (["--target-org", "o\np"], "--target-org holds a control character"),
        (["--json", "--target-org", "o"], "ERROR: --json has no comparison"),
        (["--validate-transform", "", "--target-org", "o"], "ERROR: --validate-transform is blank"),
        (["--validate-transform", " "], "ERROR: --validate-transform is blank"),
        (["--validate-transform", "", "--json"], "ERROR: --validate-transform is blank"),
    ])
    def test_wrong_options_reach_no_org_and_give_one_line(self, tokens, words, says):
        ran = tokens("--validate-transform", "A", *words)
        assert (ran.code, ran.calls, ran.out, ran.err.count("\n")) == (2, [], "", 1)
        assert says in ran.err

    def test_comparison_without_an_org(self, tokens):
        ran = tokens("--validate-transform", "A")
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert ran.err.endswith("error: --validate-transform needs --target-org\n")

    def test_no_sf(self, tokens):
        ran = tokens(*self.COMPARE, sf=False)
        assert (ran.code, ran.out) == (2, "")
        assert "not on PATH" in ran.err and ran.err.count("\n") == 1

    @pytest.mark.parametrize("words", [COMPARE[2:], ["--json", *COMPARE[2:]]])
    def test_org_without_the_comparison_gets_no_call(self, tokens, words):
        for options in ({"refuses": True}, {"sf": False}):
            ran = tokens(*words, **options)
            assert (ran.code, ran.err, ran.calls) == (0, "", []) and "Title" in ran.out

    @pytest.mark.parametrize("name, says", [
        ("no.docx", "the .docx file is missing or cannot be read: no.docx"),
        (".", "the .docx file is missing or cannot be read: ."),
        ("text.docx", "'text.docx' is not a valid .docx file"), ("xml.docx", "'xml.docx' is not a valid .docx file"),
        ("empty.docx", "'empty.docx' is not a valid .docx file: it has no word/document.xml"),
        ("unknown.docx", "'unknown.docx' is not a valid .docx file"), ("sjis.docx", "'sjis.docx' is not a valid .docx file"),
        ("damaged.docx", "'damaged.docx' is not a valid .docx file"), ("packed.docx", "'packed.docx' is not a valid .docx file"),
        ("locked.docx", "'locked.docx' is not a valid .docx file"), ("newer.docx", "'newer.docx' is not a valid .docx file")])
    def test_template_that_cannot_be_read_gives_one_line(self, start, tmp_path, name, says):
        (tmp_path / "text.docx").write_text("MARKER")
        with zipfile.ZipFile(tmp_path / "xml.docx", "w") as made:
            made.writestr("word/document.xml", "<MARKER")
        zipfile.ZipFile(tmp_path / "empty.docx", "w").close()
        for file, encoding in (("unknown.docx", "MARKER"), ("sjis.docx", "shift_jis")):
            with zipfile.ZipFile(tmp_path / file, "w") as made:
                made.writestr("word/document.xml", f'<?xml version="1.0" encoding="{encoding}"?><a/>')
        with zipfile.ZipFile(tmp_path / "damaged.docx", "w", zipfile.ZIP_DEFLATED) as made:
            made.writestr("word/document.xml", "<a/>" * 9)
        whole_file = (tmp_path / "damaged.docx").read_bytes()  # 30 bytes of header and the name, then the packed data
        at = 30 + len("word/document.xml")
        (tmp_path / "damaged.docx").write_bytes(whole_file[:at] + b"\xff" + whole_file[at + 1:])
        # An unknown method; the encrypted flag; a "version needed" that is newer than zipfile reads.
        for file, field, value in (("packed.docx", 8, 99), ("locked.docx", 6, 1), ("newer.docx", 4, 99)):
            changed = bytearray(whole_file)
            for header in (field, whole_file.index(b"PK\x01\x02") + field + 2):  # the file's own header and the directory's
                changed[header] = value
            (tmp_path / file).write_bytes(changed)
        ran = start(EXTRACT_TOKENS, name, *self.COMPARE)
        assert (ran.code, ran.out, ran.err, ran.calls) == (2, "", f"ERROR: {says}\n", [])

    def test_unreadable_org_gets_one_call(self, tokens):
        ran = tokens(*self.COMPARE, refuses=True)
        assert (ran.code, ran.out, len(ran.calls)) == (2, "", 1)
        assert "FROM Organization" in ran.calls[0][3]
        assert ran.err == "ERROR: the org cannot be read with the Salesforce CLI; check the name and the sign-in: o\n"

    def test_differences_are_shown_and_exit_0(self, tokens):
        ran = tokens(*self.COMPARE, items=[OUTPUT, {**OUTPUT, "OutputFieldName": "Extra:Name", "OutputObjectName": None}])
        assert ran.code == 0 and _names_the_org_once(ran) and len(ran.calls) == 3
        assert "Aligned (1): ['Title']" in ran.out
        assert "Transform doesn't provide (1): ['Lines']" in ran.out
        assert "template doesn't use (2): ['Extra', 'Extra:Name']" in ran.out

    def test_mapper_the_org_does_not_hold(self, tokens):
        ran = tokens(*self.COMPARE, mappers=[])
        assert (ran.code, ran.err) == (1, "Org: o\nERROR: Transform ODT 'A' not found\n")

    @pytest.mark.parametrize("mappers, items", [(None, []), ([MAPPER], None)])
    def test_failed_query_prints_nothing_the_cli_answered(self, tokens, mappers, items):
        ran = tokens(*self.COMPARE, mappers=mappers, items=items)
        assert (ran.code, ran.err) == (1, f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n")
        assert "MARKER" not in ran.out and "doesn't provide" not in ran.out

    @pytest.mark.parametrize("value", [5, 0, True, False, ["0jI"], {"a": 1}, None, MISSING])
    def test_mapper_id_that_is_not_text(self, tokens, value):
        ran = tokens(*self.COMPARE, mappers=[{} if value is MISSING else {"Id": value}])
        assert (ran.code, ran.err, len(ran.calls)) == (1, self.FAILED, 2)

    @pytest.mark.parametrize("field", sorted(OUTPUT))
    @pytest.mark.parametrize("value", [5, 0, True, False, ["Title"], {"a": 1}, MISSING])
    def test_item_field_that_is_neither_text_nor_null(self, tokens, field, value):
        second = {key: text for key, text in {**OUTPUT, field: value}.items() if text is not MISSING}
        ran = tokens(*self.COMPARE, items=[OUTPUT, second])
        assert (ran.code, ran.err) == (1, self.FAILED)
        assert "Aligned" not in ran.out and "doesn't provide" not in ran.out


# ---------------------------------------------------------------------------
# document-generation: docgen_template_generate.py, run in this process with a stand-in for `subprocess.run` and a clock
# that only sleep() moves
# ---------------------------------------------------------------------------
import docgen_template_generate

GENERATE = "docgen_template_generate.py"
STARTED = json.dumps({"id": "0z3000000000001AAA", "success": True, "errors": []})
TEMPLATE = {"Id": "2dt000000000001AAA", "Name": "It's", "TokenMappingMethodType": None}
ENDED = {"Id": "0z3000000000001AAA", "Status": "Success", "ResponseText": "068000000000002,068000000000003",
         "ReferenceObject": "0Q0000000000001AAA"}
RUNNING = {**ENDED, "Status": "InProgress", "ResponseText": None}


@pytest.fixture
def generate(monkeypatch, capsys, tmp_path):
    """Run main(). A query gives the rows of the first object below that it names, or fails when they are None; each
    look at the process takes the next of `looks`, and the last one stays. `posts` are the answers to a POST."""
    def run(*words, posts=(STARTED,), looks=([ENDED],), sf=True, refuses=False, **rows):
        rows = {"DocumentTemplateContentDoc": [{"ContentDocumentId": "069000000000001AAA"}],
                "DocumentTemplate": [TEMPLATE], "ContentWorkspace": [{"Id": "058000000000001AAA"}],
                "ContentDocument": [{"Id": "069000000000009AAA"}], "ContentVersion": [{"Id": "068000000000001AAA"}], **rows}
        calls, left, waits, now = [], list(posts), list(looks), [1000.0]

        def answer(command, **options):
            calls.append(command[1:])
            if command[1] == "api":
                calls[-1] = [*command[1:], json.loads(Path(command[command.index("--body") + 1][1:]).read_text())]
                code, stdout = left[0] if isinstance(left[0], tuple) else (0, left[0])
                left.pop(0)
                return SimpleNamespace(returncode=code, stdout=stdout, stderr="MARKER")
            source = command[4].split(" FROM ", 1)[1].split()[0]
            if source == "Organization":
                return SimpleNamespace(returncode=1 if refuses else 0, stdout="MARKER", stderr="MARKER")
            if source == "DocumentGenerationProcess":
                found = waits.pop(0) if len(waits) > 1 else waits[0]
            else:
                found = rows[source]
            if found is None:
                return SimpleNamespace(returncode=1, stderr="MARKER", stdout=json.dumps(
                    {"status": 1, "name": "INVALID_FIELD", "message": "MARKER"}))
            return SimpleNamespace(returncode=0, stderr="", stdout=whole(list(found)))

        monkeypatch.setattr(_odt_cli.shutil, "which", lambda name: f"/bin/{name}" if sf else None)
        monkeypatch.setattr(subprocess, "run", answer)
        monkeypatch.setattr(docgen_template_generate, "time", SimpleNamespace(
            time=lambda: now[0], sleep=lambda seconds: now.__setitem__(0, now[0] + seconds)))
        monkeypatch.setattr(sys, "argv", [GENERATE, "--record-id", "0Q0000000000001AAA", "--template-id",
                                          "2dt000000000001AAA", *words])
        code = 0
        try:
            docgen_template_generate.main()
        except SystemExit as stopped:
            code = stopped.code or 0
        out, err = capsys.readouterr()
        return SimpleNamespace(code=code, out=out, err=err, calls=calls, waited=now[0] - 1000,
                               sent=[call[-1] for call in calls if call[0] == "api"])

    return run


class TestTemplateGenerate:
    ORG = ["--target-org", "o"]
    FAILED = f"Org: o\n{QUERY_FAILED}"
    NOT_TEXT = [5, 0, True, False, ["069"], {"a": 1}, MISSING]

    def test_help_gives_the_exit_codes_and_the_org_access(self, start):
        ran = start(GENERATE, "--help")
        assert (ran.code, ran.err, ran.calls) == (0, "", [])
        assert "Exit codes: 0 " in ran.out and "\nOrg access: writes.\n" in ran.out and "--target-org dev-scratch" in ran.out

    @pytest.mark.parametrize("words, says", [
        (["--org", "o"], "ERROR: --org is now --target-org"),
        (["--org=o"], "ERROR: --org is now --target-org"),
        (["--target-org", "o", "--target-org", "p"], "--target-org is given more than once"),
        (["--target-org", ""], "--target-org is blank"),
        (["--target-org", "o\np"], "--target-org holds a control character"),
    ])
    def test_wrong_org_option_reaches_no_org_and_gives_one_line(self, generate, words, says):
        ran = generate(*words)
        assert (ran.code, ran.calls, ran.out, ran.err.count("\n")) == (2, [], "", 1)
        assert says in ran.err

    @pytest.mark.parametrize("words", [[], [*ORG, "--dry"], [*ORG, "--timeout", "soon"]])
    def test_other_wrong_options_reach_no_org(self, generate, words):
        ran = generate(*words)
        assert (ran.code, ran.calls, ran.out) == (2, [], "")

    @pytest.mark.parametrize("more", [[], ["--dry-run"]])
    @pytest.mark.parametrize("words, says", [
        (["--record-id", ""], "--record-id is blank"), (["--record-id", " "], "--record-id is blank"),
        (["--template-id", ""], "--template-id is blank"), (["--template-id", "\t"], "--template-id is blank"),
        (["--timeout", "0"], "--timeout must be 1 or more, got: 0"), (["--timeout", "-5"], "--timeout must be 1 or more, got: -5")])
    def test_blank_id_or_no_time_to_wait_reaches_no_org(self, generate, words, says, more):
        ran = generate(*self.ORG, *words, *more)
        assert (ran.code, ran.calls, ran.out, ran.err.count("\n")) == (2, [], "", 1) and says in ran.err

    def test_shortest_time_to_wait(self, generate):
        ran = generate(*self.ORG, "--timeout", "1")
        assert ran.code == 0 and "Document generated successfully." in ran.out

    @pytest.mark.parametrize("words", [ORG, [*ORG, "--dry-run"]])
    def test_org_is_checked_before_any_other_call(self, generate, words):
        ran = generate(*words, sf=False)
        assert (ran.code, ran.out, ran.calls) == (2, "", [])
        assert "not on PATH" in ran.err and ran.err.count("\n") == 1
        ran = generate(*words, refuses=True)
        assert (ran.code, ran.out, len(ran.calls)) == (2, "", 1)
        assert ran.err == "ERROR: the org cannot be read with the Salesforce CLI; check the name and the sign-in: o\n"

    def test_document_is_generated(self, generate):
        ran = generate(*self.ORG, looks=([RUNNING], [RUNNING], [ENDED]))
        assert ran.code == 0 and _names_the_org_once(ran) and ran.waited == 6
        assert "DGP Id: 0z3000000000001AAA\n" in ran.out and "Document generated successfully." in ran.out
        assert "ContentVersion: 068000000000002\n" in ran.out and "ContentVersion: 068000000000003\n" in ran.out
        assert len(ran.sent) == 1 and json.loads(ran.sent[0]["RequestText"]) == {
            "keepIntermediate": True, "title": "It's", "templateContentVersionId": "068000000000001AAA"}

    def test_json_gives_the_record(self, generate):
        ran = generate(*self.ORG, "--json")
        assert ran.code == 0 and json.loads(ran.out[ran.out.index("{"):]) == ENDED

    def test_dry_run_sends_nothing(self, generate):
        ran = generate(*self.ORG, "--dry-run")
        assert (ran.code, ran.err, ran.sent) == (0, "Org: o\n", [])
        assert "068000000000001AAA" in ran.out

    def test_template_the_org_does_not_hold(self, generate):
        ran = generate(*self.ORG, DocumentTemplate=[])
        assert (ran.code, ran.sent) == (1, [])
        assert ran.err == "Org: o\nERROR: DocumentTemplate '2dt000000000001AAA' not found\n"

    @pytest.mark.parametrize("rows", [
        {"DocumentTemplate": None}, {"DocumentTemplateContentDoc": None}, {"ContentVersion": None},
        {"DocumentTemplateContentDoc": [], "ContentWorkspace": None},
        {"DocumentTemplateContentDoc": [], "ContentDocument": None}])
    def test_failed_query_starts_nothing_and_prints_nothing_the_cli_answered(self, generate, rows):
        ran = generate(*self.ORG, **rows)
        assert (ran.code, ran.sent) == (1, [])
        assert ran.err == f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n" and "MARKER" not in ran.out

    @pytest.mark.parametrize("source, field, nullable", [
        ("DocumentTemplate", "Id", False), ("DocumentTemplate", "Name", False),
        ("DocumentTemplate", "TokenMappingMethodType", True), ("DocumentTemplateContentDoc", "ContentDocumentId", False),
        ("ContentVersion", "Id", False), ("ContentWorkspace", "Id", False), ("ContentDocument", "Id", False)])
    def test_field_of_another_type_is_a_failed_query(self, generate, source, field, nullable):
        for value in [*self.NOT_TEXT, *([] if nullable else [None])]:
            row = {**(TEMPLATE if source == "DocumentTemplate" else {}), field: value}
            rows = {source: [{key: text for key, text in row.items() if text is not MISSING}]}
            if source in ("ContentWorkspace", "ContentDocument"):
                rows["DocumentTemplateContentDoc"] = []
            ran = generate(*self.ORG, **rows)
            assert (ran.code, ran.sent, ran.err) == (1, [], self.FAILED), value

    def test_no_file_is_no_failure(self, generate):
        for rows in ({"ContentWorkspace": []}, {"ContentDocument": []}, {"ContentVersion": []}):
            ran = generate(*self.ORG, **{"DocumentTemplateContentDoc": [], **rows})
            assert (ran.code, ran.err) == (0, "Org: o\n")
            assert "templateContentVersionId" not in ran.sent[0]["RequestText"]

    def test_ids_and_the_name_are_escaped_in_the_next_query(self, generate):
        ran = generate(*self.ORG, DocumentTemplateContentDoc=[], ContentWorkspace=[{"Id": "a'b"}],
                       ContentDocument=[{"Id": "c'd"}])
        asked = " ".join(call[3] for call in ran.calls if call[0] == "data")
        assert "Title = 'It\\'s'" in asked and "'a\\'b'" in asked and "'c\\'d'" in asked

    @pytest.mark.parametrize("answer, why", NO_PROOF)
    def test_answer_that_is_no_proof_of_a_new_process(self, generate, answer, why):
        ran = generate(*self.ORG, posts=(answer,))
        assert (ran.code, ran.err) == (1, f"Org: o\nERROR: the generation process is not shown to be created: {why}\n")
        assert len(ran.sent) == 1 and "DGP Id" not in ran.out and "MARKER" not in ran.out
        assert not any("DocumentGenerationProcess WHERE" in call[3] for call in ran.calls)

    @pytest.mark.parametrize("status", ["Failure", "Blocked"])
    @pytest.mark.parametrize("text, shown", [
        ("No value\tfor\r\nToken \x1b[31m\x00\u202e{{A}}\x7f", "The org's text: No value for Token [31m{{A}}\n"),
        ("x" * 500, f"The org's text: {'x' * 500}\n"), ("x" * 501, f"The org's text: {'x' * 500}...\n"),
        ("\x1b\x00\n", ""), ("", ""), (None, "")])
    def test_failed_process_shows_the_orgs_text_alone(self, generate, status, text, shown):
        ran = generate(*self.ORG, "--json", looks=([{**ENDED, "Status": status, "ResponseText": text, "Other": "MARKER"}],))
        assert ran.code == 1
        assert ran.err == f"Org: o\nERROR: the generation failed (status: {status})\n{shown}"
        assert "DGP Id: 0z3000000000001AAA\n" in ran.out
        assert "org's text" not in ran.out and "ReferenceObject" not in ran.out and "MARKER" not in ran.out

    def test_process_that_does_not_end_in_time(self, generate):
        ran = generate(*self.ORG, "--timeout", "10", looks=([RUNNING],))
        assert (ran.code, ran.waited) == (1, 12) and "DGP Id: 0z3000000000001AAA\n" in ran.out
        assert ran.err == "Org: o\nERROR: Timed out after 10s (last status: InProgress)\n"

    def test_process_that_cannot_be_read(self, generate):
        ran = generate(*self.ORG, looks=(None,))
        assert (ran.code, ran.waited) == (1, 12)
        assert ran.err.startswith("Org: o\nERROR: ") and ran.err.endswith("ERROR: Query failed 5 times in a row\n")
        assert "MARKER" not in ran.out + ran.err

    @pytest.mark.parametrize("field", ["Id", "Status", "ResponseText", "ReferenceObject"])
    def test_process_field_of_another_type_is_a_failed_query(self, generate, field):
        for value in self.NOT_TEXT:
            row = {key: text for key, text in {**ENDED, field: value}.items() if text is not MISSING}
            ran = generate(*self.ORG, looks=([row],))
            assert ran.code == 1 and ran.err.count(QUERY_FAILED) == 5, value
            assert "generated successfully" not in ran.out


if __name__ == "__main__":
    # A pytest-style suite: run directly, it would otherwise exit 0 having collected nothing.
    # Hand the file to pytest so `python tests/skills/document-generation/test_docgen_helpers.py` runs it like the gate does.
    import pytest
    sys.exit(pytest.main(["-q", __file__]))


# ---------------------------------------------------------------------------
# document-generation: docgen_template_manage.py, in-process, with a stand-in for the CLI and for the requests package
# ---------------------------------------------------------------------------
import docgen_template_manage

MANAGE = "docgen_template_manage.py"
DRAFT = {**dict.fromkeys(docgen_template_manage.TEMPLATE_FIELDS), "Id": "2dt000000000001AAA", "Name": "It's", "VersionNumber": 1,
         "IsActive": False, "Status": "Draft", "Type": "MicrosoftWord"}
ACTIVE = {**DRAFT, "IsActive": True, "Status": "Active"}
FILE_ROW = {"Id": "068000000000001AAA", "VersionNumber": "1", "ContentSize": 2048, "CreatedDate": "2027-01-01", "Title": "A/B",
            "FileExtension": None, "ContentDocumentId": "069000000000001AAA"}
LINK = {"Id": "0aB000000000001AAA", "ContentDocumentId": "069000000000001AAA"}
WRITTEN = {"status": 0, "result": {"id": "2dt000000000001AAA", "success": True, "errors": []}}
LINKED = {"status": 0, "result": {"id": "0aB000000000009AAA", "success": True, "errors": []}}
CREATED = (201, {"id": "068000000000009AAA", "success": True, "errors": []})
CREATED_TEMPLATE = (201, {"id": "2dt000000000009AAA", "success": True, "errors": []})
DOWN, UP = "update IsActive=false Status=Draft", "update IsActive=true Status=Active"
POST_FILE, POST_TEMPLATE, PATCH = "post ContentVersion", "post DocumentTemplate", "patch DocumentTemplate/2dt000000000009AAA"
ORG_REFUSES = [{"errorCode": "INVALID_FIELD", "fields": ["Foo__c"], "message": "MARKER"}]
NO_ANSWER = object()


@pytest.fixture
def manage(monkeypatch, capsys, tmp_path):
    """Run main(). A query gives the rows of the object that it names, or fails when they are None. `edits` are the CLI's
    answers to its writes and `rest` those to the REST calls, each in turn, and then the ones that show success.
    `during` is called while a GET is out.
    `steps` has every query's object and every write, in order."""
    class Lost(Exception):
        pass

    def run(*words, edits=(), rest=(), sf=True, refuses=False, auth=None, package=True, during=None, **rows):
        rows = {"DocumentTemplate": [DRAFT], "DocumentTemplateContentDoc": [LINK], "ContentVersion": [FILE_ROW],
                "ContentWorkspace": [{"Id": "058000000000001AAA"}], "ContentDocument": [], **rows}
        steps, bodies, cli, api, tokens = [], [], list(edits), list(rest), []

        def answer(command, **options):
            if command[1:3] != ["data", "query"]:
                steps.append(f"{command[2]} {command[command.index('--values') + 1]}")
                code, body = cli.pop(0) if cli else (0, WRITTEN if command[2] == "update" else LINKED)
                if isinstance(body, Exception):
                    raise body
                return SimpleNamespace(returncode=code, stdout=body if isinstance(body, str) else json.dumps(body), stderr="MARKER")
            query = command[4]
            source = query.split(" FROM ", 1)[1].split()[0]
            steps.append(source)
            found = rows.get(source)
            if source == "Organization":
                return SimpleNamespace(returncode=1 if refuses else 0, stdout="MARKER", stderr="MARKER")
            if source == "ContentDocument" and found and "Title = " in query:
                found = [row for row in found if row.get("Title") == "It's"]
            if found is None:
                return SimpleNamespace(returncode=1, stderr="MARKER", stdout=json.dumps(
                    {"status": 1, "name": "INVALID_FIELD", "message": "MARKER"}))
            fields = query[len("SELECT "):query.index(" FROM ")].split(", ")
            return SimpleNamespace(returncode=0, stderr="", stdout=whole(
                [{field: row[field] for field in fields if field in row} for row in found]))

        def call(method):
            def send(url, headers, allow_redirects, json=None):
                assert allow_redirects is False
                assert url.startswith("https://MARKER/services/data/v68.0/sobjects/") and headers["Authorization"] == "Bearer TOKEN"
                steps.append(f"{method} {url.split('/sobjects/')[1]}")
                created = CREATED_TEMPLATE if steps[-1] == POST_TEMPLATE else CREATED
                bodies.append(json)
                if during and method == "get":
                    during()
                status, body = api.pop(0) if api else {"post": created, "patch": (204, None), "get": (200, None)}[method]
                if body is NO_ANSWER:
                    raise Lost("MARKER TOKEN")

                def parsed():
                    if body is None:
                        raise ValueError("MARKER")
                    return body
                return SimpleNamespace(status_code=status, text="MARKER", content=b"PK-file", json=parsed)
            return send

        def sign_in(org):
            tokens.append(org)
            if auth:
                raise auth
            return "https://MARKER", "TOKEN"

        monkeypatch.chdir(tmp_path)
        with zipfile.ZipFile(tmp_path / "new.docx", "w") as made:
            made.writestr("word/document.xml", "<a/>")
        (tmp_path / "cut.docx").write_bytes(b"PK\x03\x04new")
        (tmp_path / "bad.docx").write_bytes(b"text")
        monkeypatch.setattr(_odt_cli.shutil, "which", lambda name: f"/bin/{name}" if sf else None)
        monkeypatch.setattr(subprocess, "run", answer)
        monkeypatch.setattr(docgen_template_manage, "org_auth", sign_in)
        monkeypatch.setitem(sys.modules, "requests", SimpleNamespace(
            RequestException=Lost, **{method: call(method) for method in ("get", "post", "patch")}) if package else None)
        monkeypatch.setattr(sys, "argv", [MANAGE, *words])
        code = 0
        try:
            docgen_template_manage.main()
        except SystemExit as stopped:
            code = stopped.code or 0
        out, err = capsys.readouterr()
        assert "MARKER" not in out + err and "TOKEN" not in out + err
        return SimpleNamespace(code=code, out=out, err=err, steps=steps, bodies=bodies, tokens=tokens,
                               writes=[step for step in steps if " " in step and not step.startswith("get ")])

    return run


class TestTemplateManage:
    ORG = ["--target-org", "o"]
    EDIT = "update UsageType='Invoice'"
    # the command, the org's rows, and the writes in order
    WRITERS = {
        "deactivate": (["deactivate", "T"], {"DocumentTemplate": [ACTIVE]}, [DOWN]),
        "activate": (["activate", "T"], {}, [UP]),
        "upload": (["upload", "T", "new.docx"], {}, [POST_FILE]),
        "upload by title": (["upload", "T", "new.docx"],
                            {"ContentDocument": [{"Id": "069000000000001AAA", "Title": "It's"}]}, [POST_FILE]),
        "replace": (["replace", "T", "new.docx"], {"DocumentTemplate": [ACTIVE]}, [DOWN, POST_FILE, UP]),
        "create": (["create", "T", "new.docx", "--activate"], {"DocumentTemplate": []}, [POST_FILE, POST_TEMPLATE, PATCH]),
        "update": (["update", "T", "--usage-type", "Invoice"], {}, [EDIT]),
        "update active": (["update", "T", "--usage-type", "Invoice", "--reactivate"], {"DocumentTemplate": [ACTIVE]},
                          [DOWN, EDIT, UP]),
    }
    each_writer = pytest.mark.parametrize("words, rows, writes", WRITERS.values(), ids=list(WRITERS))
    COMMANDS = [["list"], ["status", "T"], ["download", "--template", "T"], *(words for words, _, _ in WRITERS.values())]

    def test_help_needs_no_package_and_gives_the_exit_codes(self, manage):
        ran = manage("--help", package=False)
        assert (ran.code, ran.err, ran.steps) == (0, "", [])
        assert "Exit codes: 0 " in ran.out and "\nOrg access: writes.\n" in ran.out and "--target-org dev-scratch" in ran.out

    @pytest.mark.parametrize("words", [["upload", "T", "new.docx"], ["replace", "T", "new.docx"], ["create", "T", "new.docx"],
                                       ["download", "--template", "T"]])
    def test_missing_package_gives_one_line(self, manage, words):
        ran = manage(*words, *self.ORG, package=False)
        assert (ran.code, ran.steps, ran.out, ran.err.count("\n")) == (2, [], "", 1)
        assert "the requests package is missing" in ran.err and "scripts/requirements.txt" in ran.err
        assert "requests>=" in (SKILL_SCRIPTS / "requirements.txt").read_text()

    @pytest.mark.parametrize("words", COMMANDS, ids=lambda words: " ".join(words))
    def test_org_option_and_the_check_before_any_other_call(self, manage, words):
        for given, says in ((["--org", "o"], "--org is now --target-org"), ([], "--target-org"),
                            ([*self.ORG, *self.ORG], "more than once"), (["--target-org", ""], "is blank")):
            ran = manage(*words, *given)
            assert (ran.code, ran.steps, ran.out) == (2, [], "") and says in ran.err, given
        ran = manage(*words, *self.ORG, sf=False)
        assert (ran.code, ran.steps, ran.out) == (2, [], "") and "not on PATH" in ran.err
        ran = manage(*words, *self.ORG, refuses=True)
        assert (ran.code, ran.steps, ran.out) == (2, ["Organization"], "")

    @pytest.mark.parametrize("words, says", [
        (["upload", "T", "none.docx"], "none.docx"), (["replace", "T", "bad.docx"], "bad.docx"), (["create", "T", "."], ": ."),
        (["create", "T", "new.docx", "--mapping-method", "ContextService"], "--context-definition"),
        *((words, "not a valid ZIP/DOCX: cut.docx") for words in (["upload", "T", "cut.docx"], ["replace", "T", "cut.docx"],
                                                                  ["create", "T", "cut.docx"])),
        (["create", "", "new.docx"], "name is blank"), (["create", " ", "new.docx"], "name is blank"),
        (["create", "a'b\"c", "new.docx"], "Name cannot hold"), (["update", "T"], "No fields to update"),
        (["update", "T", "--usage-type", "a'b\"c"], "UsageType cannot hold"), (["download"], "--version-id"),
        (["download", "--version-id", "069000000000001"], "--version-id")])
    def test_bad_local_input_gives_one_line_and_reaches_no_org(self, manage, words, says):
        ran = manage(*words, *self.ORG)
        assert (ran.code, ran.steps, ran.out, ran.err.count("\n")) == (2, [], "", 1) and says in ran.err

    @each_writer
    def test_writes_in_order(self, manage, words, rows, writes):
        ran = manage(*words, *self.ORG, **rows)
        assert (ran.code, ran.err, ran.writes, ran.steps[0]) == (0, "Org: o\n", writes, "Organization")

    @each_writer
    def test_dry_run_writes_nothing(self, manage, words, rows, writes):
        for more in ({}, {} if "create" in words else {"DocumentTemplateContentDoc": []}):
            given = {"ContentDocument": [{"Id": "069000000000001AAA", "Title": "It's"}], **rows, **more}
            ran = manage(*words, *self.ORG, "--dry-run", **given)
            assert (ran.code, ran.err, ran.writes, ran.tokens) == (0, "Org: o\n", [], []) and "[DRY RUN]" in ran.out

    @each_writer
    def test_failed_query_before_the_write(self, manage, words, rows, writes):
        sources = ["DocumentTemplate"] + (["ContentWorkspace"] if "new.docx" in words else [])
        for source in sources + (["DocumentTemplateContentDoc"] if words[0] in ("upload", "replace") else []):
            ran = manage(*words, *self.ORG, **{**rows, source: None})
            assert (ran.code, ran.writes) == (1, []), source
            assert ran.err == f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n", source

    def test_failed_query_of_a_reader(self, manage):
        for words, sources in ((["list"], ["DocumentTemplate"]),
                               (["status", "T"], ["ContentWorkspace", "DocumentTemplateContentDoc", "ContentVersion"]),
                               (["download", "--template", "T"], ["ContentVersion"]),
                               (["download", "--version-id", "068000000000001"], ["ContentVersion"])):
            for source in sources:
                ran = manage(*words, *self.ORG, **{source: None})
                assert (ran.code, ran.err) == (1, f"Org: o\n{QUERY_FAILED[:-1]} (INVALID_FIELD)\n"), (words, source)

    def test_field_of_another_type_is_a_failed_query(self, manage):
        for field, values in (("IsActive", ["false", 0, None]), ("VersionNumber", ["1", True, None]), ("Id", [5, None]),
                              ("Name", [None, ["a"]]), ("Status", [0, False]), ("TokenList", [["a"]])):
            for value in values:
                for words in (["list"], ["activate", "T"]):
                    ran = manage(*words, *self.ORG, DocumentTemplate=[{**DRAFT, field: value}])
                    assert (ran.code, ran.writes, ran.err) == (1, [], f"Org: o\n{QUERY_FAILED}"), (field, value)
        ran = manage("status", "T", *self.ORG, ContentVersion=[{**FILE_ROW, "ContentSize": "2048"}])
        assert (ran.code, ran.err) == (1, f"Org: o\n{QUERY_FAILED}")

    @pytest.mark.parametrize("answer, says", [
        ((1, {"status": 1, "name": "INVALID_FIELD", "message": "MARKER"}),
         "is not proven (INVALID_FIELD): the record may exist or be changed, so check the org before running again\n"),
        ((1, {"status": 1, "name": "ECONNRESET", "message": "MARKER"}), "is not proven (ECONNRESET): the record may exist"),
        ((1, {**WRITTEN, "status": 1, "name": "X"}), "is not proven (X)"), ((1, "MARKER"), "check the org before"),
        ((0, UnicodeDecodeError("utf-8", b"x", 0, 1, "MARKER")), "check the org before"),
        ((1, {"status": 1}), "check the org before"), ((1, {"status": 0, "name": "X"}), "check the org before"),
        ((0, {"status": 1, "name": "X"}), "check the org before"),
        ((1, WRITTEN), "; the answer names the id 2dt000000000001AAA\n"),
        ((1, WRITTEN), "check the org before running again"), ((0, {**WRITTEN, "status": 1}), "check the org before"),
        ((0, {**WRITTEN, "status": False}), "check the org before"),
        ((0, {"status": 0, "result": {"id": "x", "success": True}}), "check the org before"),
        ((0, {"status": 0, "result": {"success": True}}), "check the org before"),
        ((0, {"status": 0, "result": {"id": "", "success": True}}), "check the org before"),
        ((0, {"status": 0, "result": {"id": "2dt000000000002AAA", "success": True}}), "check the org before"),
        ((0, {"status": 0, "result": {"success": "true"}}), "check the org before"), ((0, "MARKER"), "check the org before"),
        ((0, {"status": 0, "result": {"success": 1}}), "check the org before"), ((0, []), "check the org before")])
    def test_answer_that_is_no_proof_of_a_change(self, manage, answer, says):
        for words, rows, edit in ((["activate", "T"], {}, UP), (["deactivate", "T"], {"DocumentTemplate": [ACTIVE]}, DOWN),
                                  (["update", "T", "--usage-type", "Invoice"], {}, self.EDIT)):
            ran = manage(*words, *self.ORG, edits=[answer], **rows)
            assert (ran.code, ran.writes, ran.err.count("\n")) == (1, [edit], 2) and ran.err.endswith("\n") and says in ran.err
            assert "Done" not in ran.out and "nothing was written" not in ran.err and "check the org before running again" in ran.err

    def test_cli_that_does_not_start_has_sent_nothing(self, manage):
        ran = manage("activate", "T", *self.ORG, edits=[(0, FileNotFoundError("MARKER"))])
        assert (ran.code, ran.err.count("\n")) == (1, 2) and "was not sent" in ran.err and "check the org" not in ran.err
        for error in (OSError("MARKER"), PermissionError("MARKER"), BrokenPipeError("MARKER")):  # after the start, perhaps
            ran = manage("activate", "T", *self.ORG, edits=[(0, error)])
            assert (ran.code, ran.err.count("\n")) == (1, 2) and "was not sent" not in ran.err
            assert "is not proven: the record may exist or be changed, so check the org before running again\n" in ran.err

    def test_id_of_15_characters_is_the_same_record(self, manage):
        ran = manage("activate", "T", *self.ORG, edits=[(0, {"status": 0, "result": {"id": ACTIVE["Id"][:15], "success": True}})])
        assert (ran.code, ran.writes) == (0, [UP]) and "Done" in ran.out

    def test_link_needs_the_new_records_id(self, manage):
        title = [{"Id": "069000000000001AAA", "Title": "It's"}]
        link = "create Name=\"It's\" DocumentTemplateId=2dt000000000001AAA ContentDocumentId=069000000000001AAA"
        for answer in ((0, {"status": 0, "result": {"success": True}}), (1, {"status": 1, "name": "X"})):
            ran = manage("upload", "T", "new.docx", *self.ORG, edits=[answer], DocumentTemplateContentDoc=[], ContentDocument=title)
            assert (ran.code, ran.writes) == (1, [link]) and "nothing was uploaded" in ran.err
            assert "the link of the file to the template" in ran.err and "NOT verified" not in ran.out

    @pytest.mark.parametrize("answer, says", [
        ((400, ORG_REFUSES), "was refused, and nothing was written, HTTP 400 (INVALID_FIELD, fields: Foo__c)\n"),
        ((500, None), "is not proven, HTTP 500: "), ((500, ORG_REFUSES), "is not proven, HTTP 500 (INVALID_FIELD"),
        ((400, None), "is not proven, HTTP 400: "), ((400, []), "is not proven"), ((400, [{"message": "MARKER"}]), "is not proven"),
        *(((400, [*ORG_REFUSES, {"errorCode": blank}]), "is not proven, HTTP 400") for blank in ("", " \n", None)),
        ((0, NO_ANSWER), "is not proven: "), ((201, None), "is not proven"), ((200, None), "is not proven"), ((204, None), "is not proven"),
        ((201, {"id": "x", "success": True}), "running again\n"), ((302, None), "is not proven, HTTP 302: "),
        ((201, {"id": "068000000000009AAA", "success": "true"}), "; the answer names the id 068000000000009AAA\n"),
        ((200, CREATED[1]), "; the answer names the id 068000000000009AAA\n"), ((500, CREATED[1]), "is not proven")])
    def test_post_without_proof_ends_the_command(self, manage, answer, says):
        for words, rows, rest, writes in (
                (["upload", "T", "new.docx"], {}, [answer], [POST_FILE]),
                (["replace", "T", "new.docx"], {"DocumentTemplate": [ACTIVE]}, [answer], [DOWN, POST_FILE, UP]),
                (["create", "T", "new.docx", "--activate"], {"DocumentTemplate": []}, [answer], [POST_FILE]),
                (["create", "T", "new.docx", "--activate"], {"DocumentTemplate": []}, [CREATED, answer], [POST_FILE, POST_TEMPLATE])):
            ran = manage(*words, *self.ORG, rest=rest, **rows)
            assert (ran.code, ran.writes, ran.err.count("\n")) == (1, writes, 2) and says in ran.err
            assert ("nothing was written" in ran.err) != ("check the org before running again" in ran.err)

    @pytest.mark.parametrize("method, status", [("post", 307), ("post", 308), ("patch", 302), ("patch", 307), ("get", 302)])
    def test_redirect_is_not_followed(self, monkeypatch, method, status):
        """With the real package, whose own redirect logic would send again; only its last step, the send, is a stand-in."""
        import requests
        sent = []

        def send(adapter, request, **options):
            sent.append(request.url)
            answer = requests.Response()
            answer.status_code, answer.request, answer.url, answer.raw = status, request, request.url, io.BytesIO()
            answer.headers["Location"] = "https://other.invalid/"
            return answer
        monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
        found = docgen_template_manage._rest_call(method, "X", ("https://org.invalid", "t"), "w", None if method == "get" else {})
        assert (found[0], sent) == (status, ["https://org.invalid/services/data/v68.0/sobjects/X"])

    def test_create_says_what_it_made_when_a_later_step_fails(self, manage):
        words = ["create", "T", "new.docx", "--activate", *self.ORG]
        for answer, says in (((400, ORG_REFUSES), "HTTP 400 (INVALID_FIELD"), ((0, NO_ANSWER), "is not proven: "), ((200, None), "HTTP 200"),
                             ((302, None), "check the org before running again")):
            ran = manage(*words, rest=[CREATED, CREATED_TEMPLATE, answer], DocumentTemplate=[])
            assert "ContentVersion 068000000000009AAA\n" in ran.out and "DocumentTemplate: 2dt000000000009AAA\n" in ran.out
            assert (ran.code, ran.writes[-1]) == (1, PATCH) and "created as a Draft; its activation" in ran.err and says in ran.err
        ran = manage(*words, DocumentTemplate=[], ContentVersion=None)
        assert (ran.code, ran.writes) == (1, [POST_FILE, POST_TEMPLATE]) and "do not activate" in ran.err
        assert "ContentVersion 068000000000009AAA\n" in ran.out and "DocumentTemplate: 2dt000000000009AAA\n" in ran.out
        ran = manage(*words, rest=[CREATED, (400, ORG_REFUSES)], DocumentTemplate=[])
        assert ran.code == 1 and "ContentVersion 068000000000009AAA\n" in ran.out

    def test_failed_deactivation_sends_no_edit(self, manage):
        for name in ("replace", "update active"):
            words, rows, _ = self.WRITERS[name]
            ran = manage(*words, *self.ORG, edits=[(1, {"status": 1})], **rows)
            assert (ran.code, ran.writes) == (1, [DOWN])

    def test_recovery_command_has_the_scripts_path_and_the_new_option(self, monkeypatch, capsys):
        monkeypatch.setattr(docgen_template_manage, "_sf_update", lambda sobject, record_id, values, org: "false" in values)
        monkeypatch.setattr(docgen_template_manage, "_rows", lambda *words: [{"IsActive": False, "Status": "Draft"}])
        with pytest.raises(SystemExit) as stopped, docgen_template_manage._deactivated(ACTIVE, "a b"):
            pass
        said = capsys.readouterr().err
        assert stopped.value.code == 1 and "IsActive=False, Status=Draft" in said
        assert shlex.split(said.splitlines()[-1]) == ["python3", str(SKILL_SCRIPTS / MANAGE), "activate", ACTIVE["Id"],
                                                      "--target-org", "a b"]

    def test_no_sign_in_gives_one_line(self, manage):
        for words, rows, _ in (self.WRITERS["upload"], self.WRITERS["replace"], self.WRITERS["create"],
                               (["download", "--version-id", "068000000000001"], {}, [])):
            for error in (docgen_template_manage.SfTokenError("MARKER"), UnicodeDecodeError("utf-8", b"x", 0, 1, "MARKER")):
                ran = manage(*words, *self.ORG, auth=error, **rows)
                assert (ran.code, ran.writes, ran.err.count("\n")) == (2, [], 2) and "no address and access token" in ran.err

    def test_partial_title_is_refused_by_the_writers_alone(self, manage):
        one = {"DocumentTemplateContentDoc": [], "ContentDocument": [{"Id": "069000000000007AAA", "Title": "It's old"}]}
        two = {**one, "ContentDocument": [*one["ContentDocument"], {"Id": "069000000000008AAA", "Title": "It's older"}]}
        for words in (["upload", "T", "new.docx"], ["replace", "T", "new.docx"]):
            for rows in (one, two):
                for more in ([], ["--dry-run"]):
                    ran = manage(*words, *self.ORG, *more, **{**rows, "DocumentTemplate": [ACTIVE]})
                    assert (ran.code, ran.writes, ran.out, ran.err.count("\n")) == (2, [], "", 2)
                    assert "--content-doc-id" in ran.err and "069000000000007AAA" in ran.err
        for words in (["status", "T"], ["download", "--template", "T", "-o", "got.docx"]):
            ran = manage(*words, *self.ORG, **one)
            assert ran.code == 0 and "WARNING: Exact title match failed" in ran.err
            Path("got.docx").unlink(missing_ok=True)

    def test_status_of_a_template_without_a_file_is_still_shown(self, manage):
        ran = manage("status", "T", *self.ORG, DocumentTemplateContentDoc=[])
        assert ran.code == 0 and "not resolved" in ran.out

    def test_download(self, manage):
        ran = manage("download", "--template", "T", *self.ORG, "-o", "got.docx")
        assert (ran.code, ran.writes, Path("got.docx").read_bytes()) == (0, [], b"PK-file")
        for target, says in (("got.docx", "already exists"), ("none/got.docx", "cannot write the file")):
            ran = manage("download", "--template", "T", *self.ORG, "-o", target)
            assert (ran.code, ran.err.count("\n")) == (2, 2) and says in ran.err and target in ran.err
        for answer, says in (((404, ORG_REFUSES), "HTTP 404 (INVALID_FIELD"), ((0, NO_ANSWER), "got no answer\n")):
            ran = manage("download", "--template", "T", *self.ORG, "-o", "new.bin", rest=[answer])
            assert ran.code == 1 and says in ran.err and not Path("new.bin").exists()

    def test_no_command_is_a_wrong_option(self, manage):
        ran = manage()
        assert (ran.code, ran.steps, ran.out) == (2, [], "") and "the following arguments are required: command" in ran.err

    def test_download_without_an_output_takes_only_a_file_name_from_the_org(self, manage, tmp_path):
        by_id, by_name = ["--version-id", "068000000000001"], ["--template", "T"]
        outside = tmp_path.parent / f"{tmp_path.name}-outside"
        for words, rows, name in (
                (by_id, {"ContentVersion": [{**FILE_ROW, "Title": "A/B"}]}, "B.bin"),
                (by_id, {"ContentVersion": [{**FILE_ROW, "Title": f"../{outside.name}"}]}, f"{outside.name}.bin"),
                (by_id, {"ContentVersion": [{**FILE_ROW, "Title": str(outside), "FileExtension": "pdf"}]}, f"{outside.name}.pdf"),
                (by_name, {"DocumentTemplate": [{**DRAFT, "Name": "A/C"}]}, "C.docx")):
            ran = manage("download", *words, *self.ORG, **rows)
            assert (ran.code, ran.err) == (0, "Org: o\n") and Path(name).read_bytes() == b"PK-file", name
            assert f"-> {name}\n" in ran.out and not list(tmp_path.parent.glob(f"{outside.name}*")), name

    def test_download_looks_for_an_existing_file_first(self, manage, tmp_path):
        (tmp_path / "B.bin").write_bytes(b"mine")
        for more in ([], ["-o", "B.bin"]):
            ran = manage("download", "--version-id", "068000000000001", *self.ORG, *more)
            assert (ran.code, ran.steps, ran.tokens, ran.out) == (2, ["Organization", "ContentVersion"], [], ""), more
            assert "'B.bin' already exists" in ran.err and (tmp_path / "B.bin").read_bytes() == b"mine"

    @pytest.mark.parametrize("command", ["upload", "replace"])
    def test_content_doc_id_has_the_form_of_an_id(self, manage, command):
        for value in ("", " ", "069", "069000000000001A", "069000000000001AAA\n", "069000000000001 Name=x"):
            for more in ([], ["--dry-run"]):
                ran = manage(command, "T", "new.docx", *self.ORG, "--content-doc-id", value, *more)
                assert (ran.code, ran.steps, ran.out, ran.err.count("\n")) == (2, [], "", 1), value
                assert "--content-doc-id must be a record id" in ran.err
        for value in ("069000000000001", "069000000000001AAA"):
            ran = manage(command, "T", "new.docx", *self.ORG, "--content-doc-id", value, "--dry-run")
            assert ran.code == 0 and f"ContentDocument {value}," in ran.out

    def test_download_takes_a_template_or_a_version(self, manage):
        ran = manage("download", "--template", "T", "--version-id", "068000000000001", *self.ORG)
        assert (ran.code, ran.steps, ran.out) == (2, [], "") and "not allowed with argument" in ran.err

    @pytest.mark.parametrize("command", ["upload", "replace"])
    def test_failed_sign_in_leaves_no_new_link(self, manage, command):
        rows = {"DocumentTemplate": [ACTIVE], "DocumentTemplateContentDoc": [],
                "ContentDocument": [{"Id": "069000000000001AAA", "Title": "It's"}]}
        ran = manage(command, "T", "new.docx", *self.ORG, auth=docgen_template_manage.SfTokenError("MARKER"), **rows)
        assert (ran.code, ran.writes, ran.err.count("\n")) == (2, [], 2) and "no address and access token" in ran.err

    def test_download_makes_a_new_file_or_none(self, manage, tmp_path):
        words = ["download", "--version-id", "068000000000001", *self.ORG]
        link, target = tmp_path / "link.bin", tmp_path / "elsewhere.bin"
        link.symlink_to(target)
        ran = manage(*words, "-o", "link.bin")
        assert (ran.code, ran.steps, ran.out) == (2, ["Organization", "ContentVersion"], "") and "already exists" in ran.err
        assert link.is_symlink() and not target.exists()
        for failing in ({"rest": [(404, ORG_REFUSES)]}, {"rest": [(0, NO_ANSWER)]},
                        {"auth": docgen_template_manage.SfTokenError("MARKER")}):
            assert manage(*words, "-o", "got.bin", **failing).code in (1, 2) and not (tmp_path / "got.bin").exists()

    def test_download_overwrites_only_for_the_value_1(self, manage, monkeypatch, tmp_path):
        words, mine = ["download", "--version-id", "068000000000001", *self.ORG, "-o", "got.bin"], tmp_path / "got.bin"
        mine.write_bytes(b"mine")
        for value in ("", "0", "true", "11"):
            monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", value)
            ran = manage(*words)
            assert (ran.code, mine.read_bytes()) == (2, b"mine") and "already exists" in ran.err, value
        monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", "1")
        assert (manage(*words, rest=[(404, ORG_REFUSES)]).code, mine.read_bytes()) == (1, b"mine")
        assert (manage(*words).code, mine.read_bytes()) == (0, b"PK-file")

    @pytest.mark.parametrize("words", [["activate", "T"], ["deactivate", "T"], ["upload", "T", "new.docx"],
                                       ["replace", "T", "new.docx"], ["update", "T", "--usage-type", "Invoice"]])
    def test_template_id_has_the_form_of_an_id(self, manage, words):
        for value in ("", " ", "T", "2dt00000000001", "2dt0000000000001", "2dt00000000000001", "2dt000000000001AAA\n"):
            for more in ([], ["--dry-run"]):
                ran = manage(*words, *self.ORG, "--template-id", value, *more)
                assert (ran.code, ran.steps, ran.out, ran.err.count("\n")) == (2, [], "", 1), value
                assert "--template-id must be a record id" in ran.err
        for value in ("2dt000000000001", "2dt000000000001AAA"):
            assert manage(*words, *self.ORG, "--template-id", value, "--dry-run").code == 0

    @pytest.mark.parametrize("command", ["activate", "deactivate", "upload", "replace", "update"])
    def test_template_id_is_a_templates_id(self, manage, command):
        words = self.WRITERS[command][0]
        for value in ("QuoteProposal01", "069000000000001AAA"):
            ran = manage(*words, *self.ORG, "--template-id", value)
            assert (ran.code, ran.steps, ran.out, ran.err.count("\n")) == (2, [], "", 1) and "starts with 2dt" in ran.err

    def test_failed_download_leaves_every_file_as_it_was(self, manage, monkeypatch, tmp_path):
        """No temporary file stays, and the old file is whole under overwrite, also when the write or the move fails."""
        def fails(*_):
            raise OSError(28, "No space")
        (tmp_path / "old.docx").write_bytes(b"old")
        (tmp_path / "folder").mkdir()
        manage("list", *self.ORG)  # the fixture's own files are there before the look

        def files():
            return {path.name: path.is_file() and path.read_bytes() for path in tmp_path.iterdir()}
        before = files()
        for target, overwrite in (("old.docx", "1"), ("new.bin", "")):
            monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", overwrite)
            words = ["download", "--template", "T", *self.ORG, "-o", target]
            for answer in ((404, ORG_REFUSES), (0, NO_ANSWER), (302, None)):
                assert (manage(*words, rest=[answer]).code, files()) == (1, before), (target, answer)
            assert (manage(*words, auth=docgen_template_manage.SfTokenError("MARKER")).code, files()) == (2, before)
            with monkeypatch.context() as patch:
                patch.setattr(os, "fdopen", fails)  # the temporary file is there by then
                ran = manage(*words)
                assert (ran.code, files()) == (2, before) and "cannot write the file (No space)" in ran.err
        monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", "1")
        ran = manage("download", "--template", "T", *self.ORG, "-o", "folder")
        assert (ran.code, files()) == (2, before) and "cannot write the file" in ran.err and "Saved" not in ran.out

    def test_file_that_appears_during_the_download_is_not_touched(self, manage, tmp_path):
        """Not a file, and not a dangling link either."""
        words, target = ["download", "--template", "T", *self.ORG, "-o", "new.bin"], tmp_path / "new.bin"
        for appears in (lambda: target.write_bytes(b"theirs"), lambda: target.symlink_to("nowhere")):
            for answer, code, says in (((404, ORG_REFUSES), 1, "HTTP 404"), ((200, None), 2, "'new.bin' already exists")):
                ran = manage(*words, rest=[answer], during=appears)
                assert (ran.code, ran.err.count("\n")) == (code, 2) and says in ran.err and "Saved" not in ran.out
                assert os.readlink(target) == "nowhere" if target.is_symlink() else target.read_bytes() == b"theirs"
                assert not list(tmp_path.glob(".docgen-*"))
                target.unlink()

    def test_file_system_without_links(self, manage, monkeypatch, tmp_path):
        def refuses(*_):
            raise OSError(45, "Operation not supported")
        monkeypatch.setattr(os, "link", refuses)
        ran = manage("download", "--template", "T", *self.ORG, "-o", "new.bin")
        assert (ran.code, ran.err.count("\n")) == (1, 2) and "refused the link" in ran.err and "Saved" not in ran.out
        assert not (tmp_path / "new.bin").exists() and not list(tmp_path.glob(".docgen-*"))
        ran = manage("download", "--template", "T", *self.ORG, "-o", "new\nname.bin")
        assert (ran.code, ran.err.count("\n")) == (1, 2) and ran.err.endswith("): new name.bin\n")

    def test_saved_download_leaves_the_file_and_nothing_else(self, manage, monkeypatch, tmp_path):
        folder, during = tmp_path / "folder", []
        folder.mkdir()
        for overwrite, there in (("", []), ("1", ["got.docx"])):
            monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", overwrite)
            ran = manage("download", "--template", "T", *self.ORG, "-o", "folder/got.docx",
                         during=lambda: during.append(os.listdir(folder)))
            assert (ran.code, os.listdir(folder)) == (0, ["got.docx"]) and "  Saved: folder/got.docx (" in ran.out
            assert during.pop() == there  # no temporary file before the org has answered

    def test_download_under_a_umask_that_takes_the_owners_write_bit(self, manage, monkeypatch, tmp_path):
        manage("list", *self.ORG)  # the fixture's own files are made under the usual umask
        for overwrite in ("", "1"):
            monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", overwrite)
            usual = os.umask(0o222)
            try:
                ran = manage("download", "--template", "T", *self.ORG, "-o", "got.docx")
            finally:
                os.umask(usual)
            got = tmp_path / "got.docx"
            assert (ran.code, got.read_bytes(), got.stat().st_mode & 0o777) == (0, b"PK-file", 0o444)

    def test_refused_cleanup_hides_no_result(self, manage, monkeypatch, tmp_path):
        """And after a replace there is nothing to clean up."""
        asked = []

        def refuses(path, **_):
            asked.append(path)
            raise PermissionError(13, "Permission denied")
        words, target = ["download", "--template", "T", *self.ORG, "-o", "got.docx"], tmp_path / "got.docx"
        monkeypatch.setattr(os, "unlink", refuses)
        ran = manage(*words)
        assert (ran.code, len(asked), target.read_bytes()) == (0, 1, b"PK-file") and "Saved" in ran.out
        os.remove(target)
        ran = manage(*words, during=lambda: target.write_bytes(b"theirs"))
        assert (ran.code, len(asked), ran.err.count("\n")) == (2, 2, 2) and "already exists" in ran.err
        monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", "1")
        ran = manage(*words)
        assert (ran.code, len(asked), target.read_bytes()) == (0, 2, b"PK-file") and "Saved" in ran.out

    def test_download_through_a_link_and_back_up(self, manage, tmp_path):
        """The OS takes `here/link/..` to be `there`, and nothing is made in `here`."""
        here, there = tmp_path / "here", tmp_path / "there"
        here.mkdir()
        (there / "sub").mkdir(parents=True)
        (here / "link").symlink_to(there / "sub")
        here.chmod(0o555)
        try:
            ran = manage("download", "--template", "T", *self.ORG, "-o", "here/link/../got.docx")
        finally:
            here.chmod(0o755)
        assert (ran.code, sorted(os.listdir(there)), os.listdir(here)) == (0, ["got.docx", "sub"], ["link"])

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can search every folder")
    def test_download_into_a_folder_that_cannot_be_searched_asks_for_no_token(self, manage, monkeypatch, tmp_path):
        closed = tmp_path / "closed"
        closed.mkdir()
        (closed / "there.bin").write_bytes(b"mine")
        for overwrite in ("", "1"):
            monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", overwrite)
            for name in ("there.bin", "new.bin"):
                closed.chmod(0o600)
                try:
                    ran = manage("download", "--version-id", "068000000000001", *self.ORG, "-o", f"closed/{name}")
                finally:
                    closed.chmod(0o755)
                assert (ran.code, ran.tokens, ran.out, ran.err.count("\n")) == (2, [], "", 2), (overwrite, name)
                assert f"cannot write the file (Permission denied): closed/{name}" in ran.err
        assert os.listdir(closed) == ["there.bin"] and (closed / "there.bin").read_bytes() == b"mine"

    def test_downloaded_file_has_the_permissions_of_any_new_file(self, manage, monkeypatch, tmp_path):
        (tmp_path / "any").write_bytes(b"")
        for overwrite in ("", "1"):
            monkeypatch.setenv("DOCGEN_FORCE_OVERWRITE", overwrite)
            assert manage("download", "--template", "T", *self.ORG, "-o", "new.bin").code == 0
            assert (tmp_path / "new.bin").stat().st_mode == (tmp_path / "any").stat().st_mode

    def test_help_names_the_one_write_that_is_sent_again(self, manage):
        text = " ".join(manage("--help").out.split())
        assert "No write is sent a second time, with one exception: an activation that Ctrl-C interrupts" in text
        assert "is sent again when the template reads inactive" in text

    def test_id_given_as_the_name_has_15_or_18_characters(self, manage):
        for value in ("2dt0000000000001", "2dt00000000000001", "2dt000000000001\n"):
            ran = manage("status", value, *self.ORG)
            assert (ran.code, ran.steps) == (2, ["Organization"]) and "Invalid Salesforce Id format" in ran.err
