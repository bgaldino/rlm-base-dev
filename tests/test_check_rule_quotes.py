"""Offline fixtures for scripts/ai/check_rule_quotes.py (temp-dir rules and skills).

Stdlib only. Run with: python tests/test_check_rule_quotes.py
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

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

    def test_a_link_is_quoted_as_the_page_writes_it(self):
        self.rule("- Read the [second page](references/second.md#top) first.")
        self.assert_passes(1)
        for changed in ("- Read the second page first.", "- Read the [second page](references/third.md) first."):
            with self.subTest(changed=changed):
                self.rule(changed)
                self.assert_one_problem("references/second.md#top")

    def test_a_link_target_inside_code_matters(self):
        self.write(SOURCE, "- Type `[a](1)`.\n")
        self.rule("- Type `[a](2)`.")
        self.assert_one_problem("[a](2)", "[a](1)")

    def test_a_link_target_with_brackets_is_quoted_as_it_is(self):
        self.write(SOURCE, "- [Keep.](foo(bar).md)\n")
        self.rule("- [Keep.](foo(bar).md)")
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

    def test_a_source_path_with_a_nul_byte_is_refused_in_one_line(self):
        self.rule("- Never edit the output.", source="skills/de\0mo/SKILL.md")
        self.assert_one_problem("only `skills/` and `AGENTS.md`")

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

    def test_a_quote_with_no_source_line_fails(self):
        self.write(".cursor/rules/demo.mdc", FRONT + "> - Never edit the output.\n")
        self.assert_one_problem("names no source")

    def test_too_many_quotes_fail(self):
        # Literals, not MAX_QUOTES: the pages say five, so a changed constant must fail here.
        self.rule(*["- Never edit the output."] * 5)
        self.assert_passes(5)
        self.rule(*["- Never edit the output."] * 6)
        self.assert_one_problem("6 quoted blocks", "at most 5")

    def test_an_unreadable_rule_or_source_fails(self):
        self.write(".cursor/rules/demo.mdc", b"\xff\xfe")
        self.assert_one_problem("not UTF-8")
        self.rule("- Never edit the output.")
        self.write(SOURCE, b"\xff\xfe")
        self.assert_one_problem(SOURCE, "not UTF-8")

    def refused(self, body, line, *needles):
        """The rule's own text, and the line of that text that is refused (1 is its first)."""
        head = FRONT + f"From `{SOURCE}`:\n\n"
        self.write(".cursor/rules/demo.mdc", head + body)
        self.assert_one_problem(f"line {head.count(chr(10)) + line}:", *needles)

    def test_an_indented_quote_is_refused(self):
        for marker in ("  > -", "   >", "\t> -", "- > -", "1. >"):
            with self.subTest(marker=marker):
                self.refused(f"> - Never edit the output.\n\n{marker} Invented.\n", 3, "column one")

    def test_an_indented_quote_alone_is_refused_rather_than_called_no_quote(self):
        self.refused("  > - Never edit the output.\n", 1, "column one")

    def test_a_quote_marker_without_its_space_is_refused(self):
        for line in (">- Never edit the output.", ">\t- Never edit the output."):
            with self.subTest(line=line):
                self.refused(line + "\n", 1, "`> `")

    def test_a_line_that_continues_a_quote_without_its_marker_is_refused(self):
        self.refused("> - Never edit the output.\nexcept on Tuesdays.\n", 2, "blank line")

    def test_an_empty_item_is_refused(self):
        self.write(SOURCE, SKILL + "\n- \n")
        for line in ("> -", "> - ", "> 3.", "> *  "):
            with self.subTest(line=line):
                self.refused(f"> - Never edit the output.\n{line}\n", 2, "empty item")

    def test_a_quote_with_no_text_is_refused(self):
        self.refused("> - Never edit the output.\n\n>\n> \n", 3, "empty quote")

    def test_a_code_fence_or_an_html_comment_in_a_rule_is_refused(self):
        # A quote inside either is an example or is not shown at all.
        for line in ("```markdown", "~~~", "      ```", "\t~~~ text", "- ```", "> ```", "> - ```", "<!--", "A <!-- x"):
            with self.subTest(line=line):
                self.refused(f"> - Never edit the output.\n\n{line}\n", 3, "no code fence and no HTML comment")

    def test_a_quote_that_stands_only_in_an_example_or_a_comment_fails(self):
        for before, after in (("```markdown", "```"), ("~~~", "~~~"), ("<!--", "-->")):
            with self.subTest(before=before):
                self.write(".cursor/rules/demo.mdc", FRONT + f"From `{SOURCE}`:\n\n{before}\n\n"
                           f"> - Never edit the output.\n\n{after}\n")
                code, out, _ = self.run_main()
                self.assertEqual(code, 1, out)
                self.assertIn("line 11:", out)

    def test_text_in_a_fence_of_the_page_is_no_match(self):
        # A blank line ends the item, so only the fence can keep it from matching.
        item = "\n- Never edit the output.\n\n"
        fenced = (f"```markdown\n{item}```\n", f"~~~\n{item}~~~\n", f"````\n```\n{item}```\n{item}````\n",
                  "- Like this:\n\n  ```\n  - Never edit the output.\n\n  ```\n",
                  f"- ```\n{item}  ```\n", f"2. ~~~\n{item}   ~~~\n")
        self.rule("- Never edit the output.")
        for example in fenced:
            with self.subTest(example=example):
                self.write(SOURCE, SKILL.replace("3. Never edit the output.", "3. Gone.") + "\n" + example)
                self.assert_one_problem("Never edit the output.")
                self.write(SOURCE, SKILL + "\n" + example)
                self.assert_passes(1)

    def test_a_fence_of_the_page_closes_at_most_three_spaces_deeper_than_it_opens(self):
        self.rule("- Never edit the output.")
        for opener, content, closer in (("```markdown", "    ```", "   ```"), ("  ~~~", "      ~~~", "     ~~~"),
                                        ("- ```", "      ```", "     ```"), ("```", "\t```", "```"),
                                        ("```", "```text", "```"),
                                        (" ```", "text", "\t```")):  # the tab is four columns, just inside
            with self.subTest(opener=opener, content=content):
                self.write(SOURCE, f"{opener}\n{content}\n- Never edit the output.\n\n{closer}\n")
                self.assert_one_problem("nothing like it")
                self.write(SOURCE, f"{opener}\n{content}\n{closer}\n- Never edit the output.\n")
                self.assert_passes(1)

    def test_inline_code_of_three_backticks_opens_no_fence(self):
        self.write(SOURCE, "```x``` is a word.\n\n- Never edit the output.\n")
        self.rule("- Never edit the output.")
        self.assert_passes(1)

    def test_a_quote_that_the_page_has_twice_fails(self):
        self.write(SOURCE, SKILL + "\n## Old\n\n- Never edit the output.\n")
        self.rule("- Never edit the output.")
        self.assert_one_problem(SOURCE, "Never edit the output.", "matches 2 places")

    def link(self, rel, target):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        os.symlink(target, path)

    def test_a_link_that_leaves_the_allowed_place_is_refused(self):
        outside = tempfile.NamedTemporaryFile("w", suffix=".md")
        self.addCleanup(outside.close)
        outside.write("- Never edit the secret output.\n")
        outside.flush()
        self.write("docs/guide.md", "- Never edit the secret output.\n")
        for source, target in (("skills/a.md", outside.name), ("skills/a.md", self.root / "docs/guide.md"),
                               ("AGENTS.md", self.root / SOURCE), ("AGENTS.md", outside.name),
                               ("skills/a.md", self.root / "docs/gone.md")):
            with self.subTest(source=source, target=str(target)):
                self.link(source, target)
                self.rule("- Never edit the output.", source=source)
                self.assert_one_problem(source, "link")
                self.assertNotIn("secret", self.run_main()[1])

    def test_a_skills_folder_that_is_a_link_is_refused(self):
        os.rename(self.root / "skills", self.root / "elsewhere")
        os.symlink(self.root / "elsewhere", self.root / "skills")
        self.rule("- Never edit the output.")
        self.assert_one_problem(SOURCE, "link")

    def test_a_source_that_cannot_be_read_is_not_called_missing(self):
        self.write("skills/folder.md/x", "")
        self.rule("- Never edit the output.", source="skills/folder.md")
        self.assert_one_problem("skills/folder.md", "cannot be read")

    def test_a_rule_that_cannot_be_read_is_one_line(self):
        self.link(".cursor/rules/demo.mdc", "gone.mdc")
        self.assert_one_problem("a link to a file that does not exist")
        self.assertIn("in 1 rule(s), 1 problem(s)", self.run_main()[1])
        (self.root / ".cursor/rules/demo.mdc").unlink()
        self.write(".cursor/rules/demo.mdc/x", "")
        self.assert_one_problem("cannot be read")

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "root reads a file of mode 000")
    def test_a_file_without_read_permission_is_one_line(self):
        for rel in (".cursor/rules/demo.mdc", SOURCE):
            with self.subTest(rel=rel):
                self.rule("- Never edit the output.")
                (self.root / rel).chmod(0)
                self.addCleanup((self.root / rel).chmod, 0o600)
                self.assert_one_problem("cannot be read")
                (self.root / rel).chmod(0o600)

    def test_every_rule_is_read_not_only_the_first(self):
        self.rule("- Never edit the output.", name="a-good-one")
        self.rule("- Not in the source.")
        self.assert_one_problem("Not in the source.")

    def test_a_rule_in_a_nested_directory_is_checked(self):
        self.rule("- Never edit the output.")
        self.rule("- Not in the source.", name="deep/er/nested")
        code, out, _ = self.run_main()
        self.assertEqual((code, out.count("[ERROR]")), (1, 1), out)
        self.assertIn(".cursor/rules/deep/er/nested.mdc: ", out)
        self.assertIn("in 2 rule(s), 1 problem(s)", out)

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "root lists a directory of mode 000")
    def test_a_directory_that_cannot_be_listed_is_one_line(self):
        self.rule("- Never edit the output.")
        self.rule("- Not in the source.", name="deep/nested")
        for rel in (".cursor/rules/deep", ".cursor/rules"):
            with self.subTest(rel=rel):
                (self.root / rel).chmod(0)
                self.addCleanup((self.root / rel).chmod, 0o700)
                code, out, err = self.run_main()
                (self.root / rel).chmod(0o700)
                self.assertEqual((code, err, out.count("[ERROR]")), (1, "", 1), out)
                self.assertIn(f"[ERROR] {rel}: the directory cannot be listed", out)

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
