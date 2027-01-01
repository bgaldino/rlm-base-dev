"""Offline fixtures for scripts/ai/check_rule_quotes.py (temp-dir rules and skills).

Stdlib only. Run with: python tests/test_check_rule_quotes.py
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import check_rule_quotes as quotes  # noqa: E402

SOURCE = "skills/demo/SKILL.md"
SKILL = """---
name: demo
---

# Demo

## Quick Rules

1. **Validate the Id** with `Id.valueOf` in a try/catch, before it is
   bound to SOQL.
2. Read the [second page](references/second.md#top) first.
   - A nested item.
3. Never edit the output.

## DO NOT

- **DO NOT** commit a debug line.
- **DO NOT** delete a row, unless the owner said so.

A paragraph that stands
on its own.
"""
FRONT = "---\ndescription: d\nglobs: x/**\nalwaysApply: false\n---\n\n# Demo\n\n"


class RuleQuotes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.write(SOURCE, SKILL)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def rule(self, *lines, source=SOURCE, name="demo"):
        self.write(f".cursor/rules/{name}.mdc",
                   FRONT + f"From `{source}`:\n\n" + "".join(f"> {line}\n" for line in lines))

    def run_main(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = quotes.main(["--root", str(self.root)])
        return code, out.getvalue(), err.getvalue()

    def assert_passes(self, count):
        code, out, err = self.run_main()
        self.assertEqual((code, err), (0, ""), out)
        self.assertIn(f"{count} quote(s) in 1 rule(s), 0 problem(s)", out)

    def assert_one_problem(self, *needles):
        code, out, _ = self.run_main()
        self.assertEqual(code, 1, out)
        problems = [line for line in out.splitlines() if "[ERROR]" in line]
        self.assertEqual(len(problems), 1, out)
        for needle in (".cursor/rules/demo.mdc", *needles):
            self.assertIn(needle, problems[0])

    def test_matching_quotes_pass(self):
        self.rule("- **DO NOT** commit a debug line.", "- Never edit the output.")
        self.assert_passes(2)

    def test_a_quoted_paragraph_passes(self):
        self.rule("A paragraph that stands on its own.")
        self.assert_passes(1)

    def test_a_changed_source_line_fails_and_shows_what_the_file_has(self):
        self.rule("- **DO NOT** commit a debug line.")
        self.write(SOURCE, SKILL.replace("a debug line.", "a log line."))
        self.assert_one_problem(SOURCE, "commit a debug line.", "commit a log line.")

    def test_a_change_far_into_a_long_line_is_shown(self):
        long = "word " * 80
        self.write(SOURCE, f"- {long}new end\n")
        self.rule(f"- {long}old end")
        self.assert_one_problem("old end", "new end")

    def test_a_removed_source_line_fails(self):
        self.rule("- **DO NOT** commit a debug line.")
        self.write(SOURCE, "# Demo\n\nNothing alike here.\n")
        self.assert_one_problem("commit a debug line.", "nothing like it")

    def test_part_of_an_item_fails(self):
        # The part left out is the exception, so a substring match would hide a changed meaning.
        self.rule("- **DO NOT** delete a row")
        self.assert_one_problem("unless the owner said so")

    def test_an_exception_added_to_the_source_fails(self):
        self.rule("- Never edit the output.")
        self.write(SOURCE, SKILL.replace("edit the output.", "edit the output. Except on Mondays."))
        self.assert_one_problem("Except on Mondays")

    def test_line_wraps_and_runs_of_spaces_do_not_matter(self):
        self.rule("- **Validate the Id**   with `Id.valueOf` in a", "  try/catch, before it is bound to SOQL.")
        self.assert_passes(1)

    def test_a_space_added_or_lost_inside_a_word_matters(self):
        self.rule("- Never edit the out put.")
        self.assert_one_problem("out put")

    def test_letter_case_matters(self):
        self.rule("- never edit the output.")
        self.assert_one_problem("never edit")

    def test_the_item_marker_does_not_matter(self):
        # Inserting a rule above renumbers the source without changing what it says.
        self.rule("7. Never edit the output.")
        self.assert_passes(1)

    def test_a_link_counts_as_its_text(self):
        # A relative link would not resolve from .cursor/rules/.
        self.rule("- Read the second page first.")
        self.assert_passes(1)

    def test_a_nested_item_is_an_item_of_its_own(self):
        self.rule("- A nested item.")
        self.assert_passes(1)

    def test_text_right_under_a_heading_or_a_fence_is_its_own_paragraph(self):
        self.write(SOURCE, "## Rules\nNever push.\n```bash\nls\n```\nAlways pull.\n")
        self.rule("Never push.", "", "Always pull.")
        self.assert_passes(2)

    def test_a_missing_source_file_fails(self):
        self.rule("- Never edit the output.", source="skills/gone/SKILL.md")
        self.assert_one_problem("skills/gone/SKILL.md", "does not exist")

    def test_a_source_outside_skills_and_agents_md_is_refused(self):
        self.write("docs/guide.md", "- Never edit the output.\n")
        self.write("CLAUDE.md", "- Never edit the output.\n")
        for source in ("docs/guide.md", "skills/../docs/guide.md", "CLAUDE.md", "/skills/demo/SKILL.md"):
            with self.subTest(source=source):
                self.rule("- Never edit the output.", source=source)
                self.assert_one_problem(source, "only `skills/` and `AGENTS.md`")

    def test_agents_md_is_a_source(self):
        self.write("AGENTS.md", "1. **DO NOT** push.\n")
        self.rule("- **DO NOT** push.", source="AGENTS.md")
        self.assert_passes(1)

    def test_a_rule_may_quote_two_sources(self):
        self.write("AGENTS.md", "1. **DO NOT** push.\n")
        self.write(".cursor/rules/demo.mdc", FRONT + f"From `{SOURCE}`:\n\n> - Never edit the output.\n\n"
                   "From `AGENTS.md`:\n\n> - **DO NOT** push.\n")
        self.assert_passes(2)

    def test_a_rule_with_no_quote_fails(self):
        self.write(".cursor/rules/demo.mdc", FRONT + f"Read `{SOURCE}`.\n")
        self.assert_one_problem("quotes nothing")

    def test_an_excepted_rule_may_quote_nothing(self):
        self.write(".cursor/rules/demo.mdc", FRONT + f"Read `{SOURCE}`.\n")
        with mock.patch.dict(quotes.NO_QUOTE_NEEDED, {"demo.mdc": "a reason"}):
            self.assert_passes(0)

    def test_an_excepted_rule_that_quotes_is_still_checked(self):
        self.rule("- Not in the source.")
        with mock.patch.dict(quotes.NO_QUOTE_NEEDED, {"demo.mdc": "a reason"}):
            self.assert_one_problem("Not in the source.")

    def test_a_quote_with_no_source_line_fails(self):
        self.write(".cursor/rules/demo.mdc", FRONT + "> - Never edit the output.\n")
        self.assert_one_problem("names no source")

    def test_too_many_quotes_fail(self):
        self.rule(*["- Never edit the output."] * (quotes.MAX_QUOTES + 1))
        self.assert_one_problem(f"{quotes.MAX_QUOTES + 1} quotes", f"at most {quotes.MAX_QUOTES}")

    def test_an_unreadable_rule_or_source_fails(self):
        self.write(".cursor/rules/demo.mdc", b"\xff\xfe")
        self.assert_one_problem("not UTF-8")
        self.rule("- Never edit the output.")
        self.write(SOURCE, b"\xff\xfe")
        self.assert_one_problem(SOURCE, "not UTF-8")

    def test_each_mismatch_has_its_own_line(self):
        self.rule("- One that is not there.", "- Never edit the output.", "- Another.")
        code, out, _ = self.run_main()
        self.assertEqual((code, out.count("[ERROR]")), (1, 2), out)

    def test_no_rules_at_all_is_an_error_not_a_pass(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("no rule files", err)

    def test_the_repository_rules_pass(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(quotes.main([]), 0, out.getvalue())


if __name__ == "__main__":
    unittest.main()
