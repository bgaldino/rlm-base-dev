"""Offline fixtures for scripts/ai/check_skill_size.py (temp-dir skill trees).

Stdlib only. Run with: python tests/test_check_skill_size.py
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import check_skill_size as size  # noqa: E402

FRONT = "---\nname: x\ndescription: d\n---\n"


class SkillSize(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def skill(self, name, text):
        folder = self.root / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_bytes(text.encode("utf-8"))
        return folder

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = size.main(["--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def test_body_is_the_text_after_the_front_matter_in_characters(self):
        self.assertEqual(size.body(FRONT + "abc"), "abc")
        self.assertEqual(size.body("no front matter"), "no front matter")
        # A rule line later in the body does not end the front matter twice.
        self.assertEqual(size.body(FRONT + "a\n---\nb"), "a\n---\nb")
        # Characters, not UTF-8 bytes; a CRLF file measures the same as an LF one.
        self.skill("accents", FRONT + "\u2192" * 5)
        self.skill("crlf", (FRONT + "ab\ncd").replace("\n", "\r\n"))
        self.assertEqual({name: chars for chars, _, name in size.measure(self.root)},
                         {"accents": 5, "crlf": 5})

    def test_reports_largest_first_and_exits_zero_by_default(self):
        self.assertEqual(size.DEFAULT_LIMIT, 18000)
        self.skill("small", FRONT + "a" * 10)
        self.skill("large", FRONT + "a" * (size.DEFAULT_LIMIT + 1))
        code, out, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn(f"2 skills, 1 with a body over {size.DEFAULT_LIMIT} characters", out)
        self.assertLess(out.index("| `large` |"), out.index("| `small` |"))
        warned = [line for line in out.splitlines() if line.startswith("WARN ")]
        self.assertEqual(len(warned), 1, out)
        self.assertIn(f"large ({size.DEFAULT_LIMIT + 1})", warned[0])
        self.assertNotIn("small", warned[0])

    def test_no_warning_when_every_body_fits(self):
        self.skill("small", FRONT + "a" * 10)
        self.assertNotIn("WARN", self.run_main()[1])

    def test_fail_over_exits_one_only_above_the_limit(self):
        self.skill("edge", FRONT + "a" * 100)
        self.assertEqual(self.run_main("--fail-over", "100")[0], 0)
        code, out, _ = self.run_main("--fail-over", "99")
        self.assertEqual(code, 1)
        self.assertIn("| `edge` | 100 | 5 | yes |", out)

    def test_sub_files_are_not_measured(self):
        folder = self.skill("parent", FRONT + "a")
        (folder / "reference.md").write_text("b" * 500, encoding="utf-8")
        self.assertEqual(self.run_main("--fail-over", "100")[0], 0)

    def test_no_skills_or_an_unreadable_one_is_a_tool_error(self):
        code, _, err = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("no skills", err)
        folder = self.skill("bad", FRONT)
        (folder / "SKILL.md").write_bytes(b"\xff\xfe")
        code, _, err = self.run_main("--fail-over", "100")
        self.assertEqual(code, 2)
        self.assertIn("SKILL.md", err)

    def test_the_repository_is_measured(self):
        names = {name for _, _, name in size.measure(REPO)}
        self.assertEqual(names, {p.parent.name for p in (REPO / "skills").glob("*/SKILL.md")})


if __name__ == "__main__":
    unittest.main()
