"""Offline fixtures for scripts/ai/check_skill_coverage.py (small git repositories in a temp folder).

Stdlib and git only. Run with: python tests/test_check_skill_coverage.py
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import check_skill_coverage as cover  # noqa: E402
import pr_gate  # noqa: E402

FRONT = "---\nname: x\ndescription: d\n---\n# Title\n\n"
GIT_ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class Coverage(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, env=GIT_ENV)

    def write(self, files, commit=None):
        """Write {path under skills/: text}; None removes the file. SKILL.md files get front matter."""
        for name, text in files.items():
            path = self.root / "skills" / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text((FRONT if name.endswith("SKILL.md") else "") + text, encoding="utf-8")
        if commit:
            self.git("add", "-A")
            self.git("commit", "-q", "-m", commit)
            self.git("tag", commit)

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cover.main(["--root", str(self.root), "--base", "base", *args])
        return code, out.getvalue(), err.getvalue()

    def lost(self, before, after):
        """The names lost by one skill whose SKILL.md goes from `before` to `after`."""
        self.write({"a/SKILL.md": before}, commit="base")
        self.write({"a/SKILL.md": after})
        out = self.run_main()[1]
        return [line.split("lost   ", 1)[1].split("  (")[0] for line in out.splitlines() if "  lost   " in line]

    # Names

    def test_a_task_name_dropped_by_a_rewording_is_lost(self):
        self.write({"a/SKILL.md": "The flow also checks the index (`check_index_readiness`).\n"}, commit="base")
        self.write({"a/SKILL.md": "The flow also checks the index.\n"})
        code, out, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("1 lost, 0 moved", out)
        self.assertEqual([line for line in out.splitlines() if line.startswith("WARN ")],
                         ["WARN a: 1 name(s) in no file of the skill any more: check_index_readiness"])
        self.assertEqual(self.run_main("--strict")[0], 1)

    def test_a_name_kept_in_any_file_of_the_skill_is_not_lost(self):
        self.write({"a/SKILL.md": "Run `load_rates`, or `sync_rates`.\n"}, commit="base")
        # One in a code block of a sub-file, one in a file that is not markdown.
        self.write({"a/SKILL.md": "See [more](references/more.md) and `scripts/run.py`.\n",
                    "a/references/more.md": "```bash\ncci task run load_rates\n```\n",
                    "a/scripts/run.py": "TASK = 'sync_rates'\n"})
        code, out, _ = self.run_main("--strict")
        self.assertEqual(code, 0, out)
        self.assertIn("No name was lost.", out)

    def test_what_counts_as_a_name(self):
        self.assertEqual(self.lost(
            "Use `cci task run load_rates --org <alias>`, `Status`, and `the plain words`.\n\n"
            "```bash\nsf data query --target-org me\n```\n\n"
            "Read [the guide](../../docs/guide.md#part).\n", "Nothing.\n"),
            ["--org", "--target-org", "Status", "docs/guide.md", "load_rates"])

    def test_a_longer_name_does_not_stand_in_for_a_shorter_one(self):
        self.assertEqual(self.lost("Set `IsActive`.\n", "Set `IsActiveNow`.\n"), ["IsActive"])

    def test_source_tags_are_names_with_their_dates(self):
        self.assertEqual(self.lost(
            "One [Measured: 2026-01-02, 264,\nscratch]. Two [Help: ind.x; [page](x.md)]. Three [Help]. [Open: a check].\n",
            "One [Measured: 2026-01-03, 264, scratch]. Two.\n"),
            ["[Help: ind.x; page]", "[Measured: 2026-01-02, 264, scratch]", "x.md"])

    def test_amounts_are_names_however_the_unit_is_written(self):
        self.assertEqual(self.lost("Wait 10 minutes, at most 40 rows, in 2 parts, 50% full.\n",
                                   "Wait a 10-min pause, at most 140 rows.\n"), ["40 row", "50 %"])

    def test_front_matter_and_generated_regions_are_not_read(self):
        region = "<!-- BEGIN GENERATED: needs -->\n**Needs:** `some_tool`\n<!-- END GENERATED: needs -->\n"
        self.assertEqual(self.lost(region + "Text.\n", "Text.\n"), [])

    # Moves

    def test_a_pure_move_into_sub_folders_loses_nothing(self):
        self.write({"a/SKILL.md": "Read [x](x.md), `skills/a/x.md` and `../b/y.md`, then `kinds/`.\n",
                    "a/x.md": "See `kinds/one.md` and [b](../b/y.md).\n", "a/kinds/one.md": "One.\n",
                    "b/SKILL.md": "Read `y.md`.\n", "b/y.md": "Why.\n"}, commit="base")
        self.write({"a/x.md": None, "a/kinds/one.md": None, "b/y.md": None,
                    "a/SKILL.md": "Read [x](references/x.md), `skills/a/references/x.md` and "
                                  "`../b/references/y.md`, then `references/kinds/`.\n",
                    "a/references/x.md": "See `kinds/one.md` and [b](../../b/references/y.md).\n",
                    "a/references/kinds/one.md": "One.\n",
                    "b/SKILL.md": "Read `references/y.md`.\n", "b/references/y.md": "Why.\n"})
        out = self.run_main("--verbose")[1]
        self.assertIn("2 changed skill(s)", out)
        self.assertEqual(out.count(" 0 lost, 0 moved"), 2, out)
        self.assertNotIn("  gone   ", out)
        self.assertEqual(out.count("routes: 0 sub-files SKILL.md does not lead to, 0 described"), 2, out)

    def test_text_another_skill_gained_is_moved_not_lost(self):
        self.write({"a/SKILL.md": "Prices first.\n\nThe log is in `PriceLog` for a day.\n"}, commit="base")
        self.write({"a/SKILL.md": "Prices first.\n", "b/SKILL.md": "The log is in `PriceLog` for a day.\n"})
        code, out, _ = self.run_main("--strict", "--verbose")
        self.assertEqual(code, 0, out)
        self.assertIn("  moved  1 to b: PriceLog", out)
        self.assertIn("0 not found word for word, 1 moved", out)

    def test_a_name_another_skill_already_had_is_still_lost_here(self):
        self.write({"a/SKILL.md": "Run `load_rates`.\n", "b/SKILL.md": "Run `load_rates`.\n"}, commit="base")
        self.write({"a/SKILL.md": "Run it.\n"})
        code, out, _ = self.run_main("--strict")
        self.assertEqual(code, 1)
        self.assertIn("  lost   load_rates  (was already in b)", out)

    def test_a_renamed_sub_file_is_not_a_lost_name(self):
        self.write({"a/SKILL.md": "Read `old-name.md`.\n", "a/old-name.md": "One.\n"}, commit="base")
        self.write({"a/SKILL.md": "Read `references/new.md`.\n", "a/old-name.md": None, "a/references/new.md": "One.\n"})
        self.assertIn("No name was lost.", self.run_main()[1])

    # Text

    def test_text_not_found_is_counted_and_listed_with_verbose(self):
        self.write({"a/SKILL.md": "- Keep this item as it is.\n- Always wait for\n  the refresh. Then price it.\n\n"
                                  "| Goal | Use this |\n|---|---|\n\n```\nrun the thing now\n```\n"}, commit="base")
        self.write({"a/SKILL.md": "1. Keep this   item as\n   it is.\n\n> Then price it.\n"})
        out = self.run_main()[1]
        self.assertIn("text: 5 pieces at the base, 3 not found word for word", out)
        self.assertNotIn("  gone   ", out)
        self.assertEqual([line[9:] for line in self.run_main("--verbose")[1].splitlines() if line.startswith("  gone")],
                         ["Always wait for the refresh.", "run the thing now", "| Goal | Use this |"])

    # Routes

    def test_a_sub_file_nothing_leads_to_is_reported(self):
        files = {"a/references/one.md": "Then [two](two.md).\n", "a/references/two.md": "Two.\n",
                 "a/examples/three.md": "Three.\n", "a/assets/four.json": "{}\n", "a/assets/five.json": "{}\n",
                 "a/scripts/six.py": "\n"}
        routes = "[one](references/one.md), `examples/*.md`, `skills/a/assets/five.json`"
        self.write({"a/SKILL.md": f"{routes}, `assets/four.json`.\n", **files}, commit="base")
        self.write({"a/SKILL.md": f"{routes}.\n"})
        out = self.run_main()[1]
        self.assertEqual([line for line in out.splitlines() if "  no way " in line], ["  no way assets/four.json"])

    def test_words_only_the_old_entry_used_are_listed(self):
        self.write({"a/SKILL.md": "- [`full.md`](references/full.md): totals, and the months left on an amendment "
                                  "([Help](https://example.com/zebra)).\n- [`other.md`](references/other.md): ramps.\n",
                    "a/references/full.md": "F.\n", "a/references/other.md": "O.\n"}, commit="base")
        self.write({"a/SKILL.md": "- [`full.md`](references/full.md): the total.\n"
                                  "- [`other.md`](references/other.md): a ramp.\n"})
        out = self.run_main()[1]
        self.assertIn("1 described with fewer words\n  words  references/full.md: amendment, help, left, months\n", out)
        # Said again anywhere in SKILL.md, or in a README.md that lists the files, the route is back.
        self.write({"a/SKILL.md": "- [`full.md`](references/full.md): the total, with help.\n"
                                  "- [`other.md`](references/other.md): a ramp.\n",
                    "a/examples/README.md": "The month left on amendments: `full.md`.\n"})
        self.assertIn("0 described with fewer words", self.run_main()[1])

    # The run itself

    def test_two_commits_the_merge_base_and_named_skills(self):
        self.write({"a/SKILL.md": "Run `load_a`.\n", "b/SKILL.md": "Run `load_b`.\n", "c/SKILL.md": "Same.\n"},
                   commit="start")
        self.git("checkout", "-q", "-b", "side")
        self.write({"a/SKILL.md": "Run it.\n", "b/SKILL.md": "Run it.\n"}, commit="tip")
        self.git("checkout", "-q", "main")
        # A name added on the base after the branch left is not the branch's loss.
        self.write({"a/SKILL.md": "Run `load_a` and `load_late`.\n"}, commit="base")
        code, out, _ = self.run_main("--head", "tip")
        self.assertEqual(code, 0)
        self.assertIn("2 changed skill(s)", out)
        self.assertEqual(out.count("WARN "), 2)
        self.assertNotIn("load_late", out)
        self.assertNotIn("## b", self.run_main("--head", "tip", "a")[1])

    def test_a_removed_skill_loses_its_names(self):
        self.write({"a/SKILL.md": "Run `load_a`.\n", "b/SKILL.md": "B.\n"}, commit="base")
        self.write({"a/SKILL.md": None})
        self.assertIn("WARN a: 1 name(s)", self.run_main()[1])

    def test_a_long_list_is_cut_in_the_warning_only(self):
        self.write({"a/SKILL.md": " ".join(f"`load_{n:02}`" for n in range(12)) + "\n"}, commit="base")
        self.write({"a/SKILL.md": "Nothing.\n"})
        out = self.run_main()[1]
        self.assertTrue(out.rstrip().endswith("load_09 and 2 more"), out)
        self.assertEqual(out.count("  lost   "), 12)

    def test_tool_errors(self):
        self.write({"a/SKILL.md": "A.\n"}, commit="base")
        code, _, err = self.run_main("nope")
        self.assertEqual((code, "nope" in err), (2, True))
        code, _, err = self.run_main("--head", "no-such-ref")
        self.assertEqual((code, err.startswith("error: git merge-base")), (2, True))


class Gate(unittest.TestCase):
    """The gate runs it as a notice, against the gate's own base."""

    def setUp(self):
        self.check = next(c for c in pr_gate.CHECKS if c["name"] == "skill_coverage")

    def test_only_the_warnings_are_shown(self):
        self.assertEqual(pr_gate.pass_notice(self.check, "## a\n  lost   x_y\nWARN a: 1 name(s)\n"), "WARN a: 1 name(s)")

    def test_a_change_under_skills_selects_it(self):
        self.assertTrue(pr_gate.selects(self.check, ["skills/a/references/x.md"]))
        self.assertFalse(pr_gate.selects(self.check, ["docs/x.md"]))

    def test_it_gets_the_base_and_never_strict(self):
        calls, real = [], pr_gate.run
        pr_gate.run = lambda cmd: calls.append(cmd) or (0, "", 0.0)
        self.addCleanup(setattr, pr_gate, "run", real)
        pr_gate.resolve(self.check, "origin/some-base")()
        self.assertEqual(calls, [["python", "scripts/ai/check_skill_coverage.py", "--base", "origin/some-base"]])
        code, out, _ = pr_gate.resolve(self.check)()
        self.assertEqual((code, len(calls)), (0, 1))
        self.assertIn("nothing was compared", pr_gate.pass_notice(self.check, out))


if __name__ == "__main__":
    unittest.main(verbosity=2)
