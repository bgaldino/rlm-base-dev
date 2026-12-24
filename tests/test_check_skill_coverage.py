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
        """Write {path under skills/: text or bytes}; None removes it. Text SKILL.md files get front matter."""
        for name, text in files.items():
            path = self.root / "skills" / name
            if text is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, bytes):
                path.write_bytes(text)
                continue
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
        self.setUp()
        self.assertEqual(self.lost("In `.agents/adapters/`, run `x --all-of-it`.\n", "No.\n"),
                         ["--all-of-it", ".agents/adapters/"])

    def test_a_longer_name_does_not_stand_in_for_a_shorter_one(self):
        for name, longer in (("IsActive", "IsActiveNow"), ("IsActive", "WasIsActive"), ("--org", "--org-name"),
                             ("load-rates", "load-rates-extra"), ("load-rates", "re-load-rates"),
                             ("load_rates", "load_rates--old"), ("load-rates", "load-rates-<x>"),
                             ("load-rates", "load-rates-*"), ("org", "--org"), ("x.md", "x.md-old")):
            with self.subTest(name=name, longer=longer):
                self.setUp()
                self.assertEqual(self.lost(f"Set `{name}`.\n", f"Set `{longer}`.\n"), [name])

    def test_a_name_is_held_whatever_stands_next_to_it(self):
        for text in ("Then load-rates.", "Then load-rates, twice.", "(see load-rates)", "[load-rates]", "load-rates: go",
                     "`load-rates`-based", "pre-`load-rates`", "`load-rates`--`other`", "**load-rates**", "load-rates - now",
                     "`docs/load-rates`", "`load-rates/more`", "`load-rates.py`", "`Task.load-rates`", "`load-rates:all`",
                     "`skill:load-rates`", "`$load-rates$x`", "`load-rates*`", "`\"load-rates\"`", "`-o x=load-rates`"):
            with self.subTest(text):
                self.setUp()
                self.assertEqual(self.lost("Run `load-rates`.\n", text + "\n"), [])

    def test_a_folder_name_is_held_by_a_longer_path(self):
        for text in ("Read `docs/more/one.md`.", "Read [one](docs/more/one.md).", "Read `docs/more/`.", "In docs/more/."):
            with self.subTest(text):
                self.setUp()
                self.assertEqual(self.lost("Look in `docs/more/`.\n", text + "\n"), [])
        for text in ("Read `docs/more-old/one.md`.", "Read `old-docs/more/one.md`.", "Read `docs/more`."):
            with self.subTest(text):
                self.setUp()
                self.assertEqual(self.lost("Look in `docs/more/`.\n", text + "\n"), ["docs/more/"])

    def test_a_word_left_in_prose_keeps_the_name_and_the_limits_say_so(self):
        self.assertEqual(self.lost("Set `Status` first.\n", "Status is a word here.\n"), [])
        readme = " ".join((REPO / "scripts/ai/README.md").read_text(encoding="utf-8").split())
        for text in (readme, " ".join(cover.__doc__.split())):
            self.assertTrue("a name that stays only as a word in prose" in text)

    def test_a_longer_name_in_another_skill_is_not_a_move(self):
        self.write({"a/SKILL.md": "Use `--org`.\n", "b/SKILL.md": "B.\n"}, commit="base")
        self.write({"a/SKILL.md": "Use it.\n", "b/SKILL.md": "Use `--org-name`.\n"})
        self.assertIn("names: 1 at the base, 1 lost, 0 moved", self.run_main()[1])

    def test_source_tags_are_names_with_their_dates(self):
        self.assertEqual(self.lost(
            "One [Measured: 2026-01-02, 264,\nscratch]. Two [Help: ind.x; [page](x.md)]. Three [Help]. [Open: a check].\n",
            "One [Measured: 2026-01-03, 264, scratch]. Two.\n"),
            ["[Help: ind.x; page]", "[Measured: 2026-01-02, 264, scratch]", "x.md"])

    def test_a_number_shows_in_the_text_only(self):
        self.assertEqual(self.lost("At most 200 approvals in 10 minutes.\n", "At most 20 approvals.\n"), [])
        self.assertIn("  gone   At most 200 approvals in 10 minutes.", self.run_main("--verbose")[1])

    def test_a_span_that_is_only_a_path_prefix_does_not_hide_the_names_after_it(self):
        for span in ("skills/", "skills/a/", "a/", "../", "./", "../../skills/", ".agents/adapters/"):
            with self.subTest(span):
                self.setUp()
                self.assertEqual(self.lost(f"Guides live under `{span}` here. Run `load_rates` daily, not `Plain`.\n",
                                           f"Guides live under `{span}` here.\n"), ["Plain", "load_rates"])
                self.setUp()
                self.assertIn("Plain", self.lost(f"Put `{span}` and `Plain` and `{span}` in.\n", "No.\n"))

    def test_spans_pair_as_markdown_pairs_them(self):
        for text in ("Used in ``when `x` is`` and then `load_rates`.",
                     "| Used in ``when `x`: `` clauses | then `load_rates` |",
                     "| a stray ` here | then `load_rates` |",
                     "| `this \\| load_rates` | x |",
                     "| x | `this\\|load_rates\\|that` | x |",
                     "| `this | load_rates` | an unescaped pipe |",
                     "| a stray ` here | `this\\| load_rates` | x |",
                     "- a stray ` here\n- then `load_rates`",
                     "+ a stray ` here\n+ then `load_rates`",
                     "1) a stray ` here\n2) then `load_rates`",
                     "a stray ` here\n\nthen `load_rates`",
                     "a stray `` run and then `load_rates`",
                     "``load_rates``",
                     "`cci task\nrun load_rates`",
                     "`a `` load_rates`",
                     "Write `<!-- BEGIN GENERATED: x -->`, `load_rates`, `<!-- END GENERATED: x -->`.",
                     "Write `<!-- BEGIN GENERATED: x -->`, `load_rates`.\n\n"
                     "<!-- BEGIN GENERATED: x -->\n<!-- END GENERATED: x -->",
                     "<!-- BEGIN GENERATED: x -->\n`<!-- END GENERATED: x -->` `z_z`\n<!-- END GENERATED: x -->\n`load_rates`",
                     "````\n```\nload_rates\n```\n````",
                     "````\n```\n````\nThen `load_rates`.",
                     "~~~\n```\n~~~\nThen `load_rates`.",
                     "~~~\nload_rates\n~~~",
                     "```sh\n# a `stray\n```\nThen `load_rates`."):
            with self.subTest(text):
                self.setUp()
                self.assertIn("load_rates", self.lost(text + "\n", "Nothing.\n"))

    def test_text_between_two_spans_of_a_row_with_a_stray_backtick_is_not_a_name(self):
        for row, found in (("| a stray ` | `Foo` bar `Baz` |", ["Baz", "Foo"]),
                           ("| a stray ` here x_y | `Foo` |", ["Foo"]),
                           ("| `this | that` bar `Baz` |", ["Baz"]),
                           ("| `` `load_rates` `` | `this | that` |", ["load_rates"]),
                           # The row pairs up although its first two cells do not.
                           ("| `this | that` | ` load_rates ` |", ["load_rates"]),
                           ("| `this | that` and ` load_rates ` |", ["load_rates"]),
                           # With no stray backtick, a span with a space at each end is a span.
                           ("| ` load_rates ` | x |", ["load_rates"])):
            with self.subTest(row):
                self.setUp()
                self.assertEqual(self.lost(row + "\n", "Nothing.\n"), found)

    def test_a_name_in_plain_prose_is_not_read_as_a_name(self):
        self.assertEqual(self.lost("Set load_rates here, then stop.\n\n```\nx\n```\nAnd sync_rates.\n", "No.\n"), [])

    def test_line_ends_and_binary_files_do_not_count_as_a_change_of_text(self):
        self.write({"a/SKILL.md": (FRONT + "Run `load_rates`.\n\n- One item stays here.\n").encode(),
                    "a/assets/x.png": b"\0\x01`gone_name`"}, commit="base")
        self.write({"a/SKILL.md": (FRONT + "Run `load_rates`.\n\n- One item stays here.\n").replace("\n", "\r\n").encode(),
                    "a/assets/x.png": b"\0\x02"})
        self.assertIn("0 changed skill(s)", self.run_main()[1])

    def test_a_folder_without_a_skill_file_is_no_skill(self):
        self.write({"a/SKILL.md": "A.\n", "shared/notes.md": "Run `load_rates`.\n", "README.md": "`x_y`\n"}, commit="base")
        self.write({"shared/notes.md": "Run.\n", "README.md": "-\n"})
        self.assertIn("0 changed skill(s)", self.run_main()[1])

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
        self.assertNotIn("  file   ", out)
        self.assertEqual(out.count("routes: 0 sub-files SKILL.md no longer leads to, 0 described"), 2, out)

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
        code, out, _ = self.run_main("--strict")
        self.assertEqual((code, "0 lost" in out), (0, True))
        self.assertIn("  file   old-name.md is not in the skill any more\n", out)

    def test_a_deleted_sub_file_is_named(self):
        self.write({"a/SKILL.md": "Start. Read [why](references/why.md).\n", "a/references/why.md": "Only prose here.\n",
                    "b/SKILL.md": "Read [why](references/why.md).\n", "b/references/why.md": "B.\n"}, commit="base")
        self.write({"a/SKILL.md": "Start.\n", "a/references/why.md": None})
        self.assertIn("WARN a: 1 file(s) deleted, renamed or moved out: references/why.md\n", self.run_main()[1])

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
        self.write({"a/SKILL.md": f"{routes}, `assets/four.json`, `scripts/six.py`.\n", **files}, commit="base")
        self.write({"a/SKILL.md": f"{routes}.\n"})
        out = self.run_main()[1]
        self.assertEqual([line for line in out.splitlines() if "  no way " in line], ["  no way assets/four.json"])
        # Moved to another folder it is still the same file; a new file nothing leads to was never led to.
        self.write({"a/assets/four.json": None, "a/references/four.json": "{}\n", "a/references/new.md": "N.\n"})
        out = self.run_main()[1]
        self.assertEqual([line for line in out.splitlines() if "  no way " in line], ["  no way references/four.json"])

    def test_every_way_to_name_a_sub_file_leads_to_it(self):
        self.write({"a/SKILL.md": "`references/one.md`, `references/two.md`, `examples/three.md`, `assets/five.json`\n",
                    "a/references/one.md": "Then [two](two.md).\n", "a/references/two.md": "Two.\n",
                    "a/examples/three.md": "Three.\n", "a/assets/five.json": "{}\n"}, commit="base")
        self.write({"a/SKILL.md": "[one](references/one.md), `examples/*.md`, `skills/a/assets/five.json`\n"})
        self.assertIn("routes: 0 sub-files", self.run_main()[1])

    def test_a_file_the_base_did_not_lead_to_is_not_reported(self):
        self.write({"a/SKILL.md": "A.\n", "a/references/one.md": "O.\n"}, commit="base")
        self.write({"a/SKILL.md": "B.\n"})
        self.assertIn("routes: 0 sub-files", self.run_main()[1])

    def test_words_only_the_old_entry_used_are_listed(self):
        self.write({"a/SKILL.md": "- [`full.md`](references/full.md): totals, and the months left on an amendment "
                                  "([Help](https://example.com/zebra)).\n- [`other.md`](references/other.md): ramps.\n",
                    "a/references/full.md": "F.\n", "a/references/other.md": "O.\n"}, commit="base")
        self.write({"a/SKILL.md": "- [`full.md`](references/full.md): the total.\n"
                                  "- [`other.md`](references/other.md): a ramp.\n"})
        self.assertIn("1 described with fewer words (--verbose lists them)\n\n", self.run_main()[1])
        out = self.run_main("--verbose")[1]
        self.assertIn("1 described with fewer words\n  words  references/full.md: amendment, help, left, months\n", out)
        # A longer file name is another file: its entry does not describe this one.
        self.write({"b/SKILL.md": "- `x.json`: one.\n- `x.json-old`: about zebras.\n",
                    "b/assets/x.json": "{}\n"}, commit="two")
        self.git("tag", "-f", "base")
        self.write({"b/SKILL.md": "- `x.json`: one.\n"})
        self.assertIn("0 described with fewer words", self.run_main("b")[1])
        self.git("tag", "-f", "base", "two~1")
        # Said again anywhere in SKILL.md, or in a README.md that lists the files, the route is back.
        self.write({"a/SKILL.md": "- [`full.md`](references/full.md): the total, with help.\n"
                                  "- [`other.md`](references/other.md): a ramp.\n",
                    "a/examples/README.md": "The month left on amendments: `full.md`.\n"})
        self.assertIn("0 described with fewer words", self.run_main()[1])

    def test_a_readme_is_not_described_by_an_entry(self):
        self.write({"a/SKILL.md": "Read `examples/README.md` about zebras.\n", "a/examples/README.md": "R.\n"},
                   commit="base")
        self.write({"a/SKILL.md": "Read `examples/README.md`.\n"})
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
        # A new skill has nothing to be compared with.
        self.write({"new/SKILL.md": "N.\n"})
        self.assertIn("0 changed skill(s)", self.run_main()[1])
        self.assertEqual(self.run_main("new")[0], 2)

    def test_notice_turns_a_tool_error_into_one_line(self):
        self.write({"a/SKILL.md": "A.\n"}, commit="base")
        self.write({"a/SKILL.md": "B.\n"})
        code, out, _ = self.run_main("--notice", "--head", "no-such-ref")
        self.assertEqual((code, len(out.splitlines())), (0, 1))
        self.assertIn("WARN skill_coverage did not finish, so this report is incomplete: OSError: git merge-base", out)

    def test_a_crash_partway_keeps_what_was_found(self):
        self.write({"a/SKILL.md": "Run `load_a`.\n", "b/SKILL.md": "B.\n"}, commit="base")
        self.write({"a/SKILL.md": "A.\n", "b/SKILL.md": "Bb.\n"})

        def broken(skill, *sides):
            if skill == "b":
                raise ValueError("two\nlines")
            return real(skill, *sides)
        real, cover.compare = cover.compare, broken
        self.addCleanup(setattr, cover, "compare", real)
        code, out, _ = self.run_main("--notice")
        self.assertEqual(code, 0)
        self.assertEqual([line for line in out.splitlines() if line.startswith(("WARN", "No name"))],
                         ["WARN a: 1 name(s) in no file of the skill any more: load_a",
                          "WARN skill_coverage did not finish, so this report is incomplete: ValueError: two lines"])
        with self.assertRaises(ValueError):
            self.run_main()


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
        self.assertEqual(calls, [["python", "scripts/ai/check_skill_coverage.py", "--notice", "--base",
                                  "origin/some-base"]])
        code, out, _ = pr_gate.resolve(self.check)()
        self.assertEqual((code, len(calls)), (0, 1))
        self.assertIn("nothing was compared", pr_gate.pass_notice(self.check, out))

    def test_an_unknown_base_is_a_notice_and_a_failed_run_is_not_hidden(self):
        code, out, _ = pr_gate.resolve(self.check, "no-such-ref")()
        self.assertEqual((code, len(out.splitlines())), (0, 1), out)
        self.assertIn("WARN skill_coverage did not finish, so this report is incomplete: OSError: git merge-base no-such-ref",
                      pr_gate.pass_notice(self.check, out))
        self.addCleanup(setattr, pr_gate, "run", pr_gate.run)
        pr_gate.run = lambda cmd: (1, "timed out after 9s", 9.0)
        self.assertEqual(pr_gate.resolve(self.check, "origin/main")(), (1, "timed out after 9s", 9.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
