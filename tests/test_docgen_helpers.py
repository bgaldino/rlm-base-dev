"""Unit tests for pure-logic helpers in scripts/docgen/ and in the document-generation skill's scripts/.

Tests functions that don't require org access — hierarchy analysis,
depth computation, pivot detection, array root extraction, SOQL escaping,
output parsing, and token extraction.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

# Add docgen scripts to path: the template scripts, and the skill's folder with the ODT scripts
REPO = Path(__file__).resolve().parent.parent
SKILL_SCRIPTS = REPO / "skills" / "document-generation" / "scripts"
sys.path[:0] = [str(SKILL_SCRIPTS), str(REPO / "scripts" / "docgen")]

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


def _answer(payload, returncode=0, stderr=""):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(stdout=text, stderr=stderr, returncode=returncode)


ORG_ROW = {"status": 0, "result": {"records": [{"Id": "00D000000000001AAA"}]}}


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

    def test_no_org(self, capsys):
        assert "--target-org" in self.refused(capsys, "x")
        assert self.parser(required=False).parse_args(["x"]).target_org is None

    def test_short_form_is_refused(self, capsys):
        self.refused(capsys, "x", "--target", "o")

    def test_help_keeps_the_text(self):
        assert "\n  kept as written" in self.parser().format_help()


class TestCheckOrg:
    @pytest.fixture
    def calls(self, monkeypatch):
        """A stand-in for `sf`: `calls.answer` is what it gives, and `calls.made` what it was asked."""
        state = SimpleNamespace(made=[], answer=_answer(ORG_ROW))

        def run(command, **_):
            state.made.append(command)
            if isinstance(state.answer, Exception):
                raise state.answer
            return state.answer

        monkeypatch.setattr(_odt_cli.shutil, "which", lambda name: f"/bin/{name}")
        monkeypatch.setattr(_odt_cli.subprocess, "run", run)
        return state

    @staticmethod
    def refused(capsys):
        with pytest.raises(SystemExit) as stopped:
            _odt_cli.check_org("o")
        out, err = capsys.readouterr()
        assert stopped.value.code == 2
        assert out == "" and err.startswith("ERROR: ") and err.count("\n") == 1
        return err

    def test_readable_org(self, capsys, calls):
        _odt_cli.check_org("o")
        assert capsys.readouterr() == ("", "Org: o\n")
        assert calls.made == [["sf", "data", "query", "-q", "SELECT Id FROM Organization LIMIT 1",
                               "--target-org", "o", "--json"]]

    def test_no_sf(self, capsys, calls, monkeypatch):
        monkeypatch.setattr(_odt_cli.shutil, "which", lambda name: None)
        assert "not on PATH" in self.refused(capsys)
        assert calls.made == []

    def test_sf_does_not_start(self, capsys, calls):
        calls.answer = OSError("bad interpreter")
        assert "did not start: bad interpreter" in self.refused(capsys)

    def test_refused_sign_in(self, capsys, calls):
        calls.answer = _answer({"status": 1, "message": "No authorization\nfound for o"}, 1, "Warning: update available")
        assert "cannot read the org o: No authorization found for o" in self.refused(capsys)

    @pytest.mark.parametrize("payload", [{"status": 0, "result": {"records": []}}, {"status": 0, "result": None}])
    def test_answer_without_a_row(self, capsys, calls, payload):
        calls.answer = _answer(payload)
        assert "no Organization row" in self.refused(capsys)

    def test_answer_that_is_not_json_is_not_printed(self, capsys, calls):
        calls.answer = _answer("something private")
        assert "something private" not in self.refused(capsys)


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
    print(json.dumps({{"status": 1, "message": "the query failed"}}))
    sys.exit(1)
print(json.dumps({{"status": 0, "result": {{"records": rows}}}}))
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
        env = {**os.environ, "PATH": str(folder), "SF_LOG": str(log), "SF_REFUSES": "1" if refuses else "",
               "SF_ROWS": json.dumps({"FROM Organization": [{"Id": "00D000000000001AAA"}], **(rows or {})})}
        done = subprocess.run([sys.executable, str(SKILL_SCRIPTS / script), *words],
                              capture_output=True, text=True, env=env, cwd=tmp_path)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return SimpleNamespace(code=done.returncode, out=done.stdout, err=done.stderr, calls=calls)

    return run


READERS = {
    "docgen_odt_compare.py": ["A", "B"],
    "docgen_odt_inspect_hierarchy.py": ["A"],
    "docgen_odt_validate.py": ["A"],
}


@pytest.mark.parametrize("script", sorted(READERS))
class TestReadersRefuse:
    @pytest.mark.parametrize("words, says", [
        (["--org", "o"], "--org is now --target-org"),
        (["--target-org", "o", "--target-org", "p"], "--target-org is given more than once"),
        (["--target-org", ""], "--target-org is blank"),
        ([], "--target-org"),
    ])
    def test_wrong_org_option_reaches_no_org(self, start, script, words, says):
        ran = start(script, *READERS[script], *words)
        assert (ran.code, ran.calls, ran.out) == (2, [], "")
        assert says in ran.err

    def test_no_sf(self, start, script):
        ran = start(script, *READERS[script], "--target-org", "o", sf=False)
        assert (ran.code, ran.out) == (2, "")
        assert "not on PATH" in ran.err and ran.err.count("\n") == 1

    def test_unreadable_org_gets_one_call(self, start, script):
        ran = start(script, *READERS[script], "--target-org", "o", refuses=True)
        assert (ran.code, ran.out, len(ran.calls)) == (2, "", 1)
        assert "FROM Organization" in ran.calls[0][3]
        assert "No authorization information found" in ran.err and ran.err.count("\n") == 1

    def test_mapper_the_org_does_not_hold(self, start, script):
        ran = start(script, *READERS[script], "--target-org", "o")
        assert ran.code == 1
        assert "ODT 'A' not found" in ran.err

    def test_failed_item_query(self, start, script):
        ran = start(script, *READERS[script], "--target-org", "o",
                    rows={"FROM OmniDataTransformItem": None, "FROM OmniDataTransform ": [MAPPER]})
        assert ran.code == 1
        assert "the query failed" in ran.err


MAPPER = {"Id": "0jI000000000001AAA", "Name": "A", "Type": "Extract", "IsActive": True,
          "InputType": "JSON", "OutputType": "JSON"}
QUERY_ITEM = {"Id": "0jJ000000000001AAA", "InputObjectName": "Quote", "InputFieldName": "Id", "OutputFieldName": "Quote",
              "OutputObjectName": "json", "InputObjectQuerySequence": 1, "FilterGroup": 0, "FilterValue": "Id"}
FIELD_ITEM = {"Id": "0jJ000000000002AAA", "InputFieldName": "Quote:Name", "OutputFieldName": "Title:Name",
              "OutputObjectName": "json", "OutputCreationSequence": 1}


def _names_the_org_once(ran):
    """The pre-flight is the first call, every call names the org, and `Org:` is on stderr once."""
    assert "FROM Organization" in ran.calls[0][3]
    assert all(call[call.index("--target-org") + 1] == "o" for call in ran.calls)
    return ran.err == "Org: o\n" and "Org: o" not in ran.out


class TestCompareOutcome:
    def compare(self, start, second_items):
        mapper_b = {**MAPPER, "Id": "0jI000000000002AAA", "Name": "B"}
        return start("docgen_odt_compare.py", "A", "B", "--target-org", "o", rows={
            "Name = 'A'": [MAPPER], "Name = 'B'": [mapper_b],
            f"= '{MAPPER['Id']}'": [QUERY_ITEM, FIELD_ITEM], f"= '{mapper_b['Id']}'": second_items})

    def test_equivalent(self, start):
        ran = self.compare(start, [QUERY_ITEM, FIELD_ITEM])
        assert ran.code == 0 and _names_the_org_once(ran)
        assert "equivalent" in ran.out

    def test_one_item_differs(self, start):
        ran = self.compare(start, [QUERY_ITEM, {**FIELD_ITEM, "OutputFieldFormat": "Integer"}])
        assert ran.code == 1 and _names_the_org_once(ran)
        assert "1 difference(s) found" in ran.out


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

    def test_one_item_in_error(self, start):
        ran = self.validate(start, [QUERY_ITEM, {**FIELD_ITEM, "InputFieldName": "Quote.Name"}])
        assert ran.code == 1 and _names_the_org_once(ran)
        assert "1 error(s)" in ran.out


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


if __name__ == "__main__":
    # A pytest-style suite: run directly, it would otherwise exit 0 having collected nothing.
    # Hand the file to pytest so `python tests/test_docgen_helpers.py` runs it like the gate does.
    import pytest
    sys.exit(pytest.main(["-q", __file__]))
