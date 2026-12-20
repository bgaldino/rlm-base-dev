"""Offline fixtures for scripts/ai/check_mirror_safety.py (the `mirror_safety` pr_gate check).

Both directions: each pattern must catch the internal citation it exists for, and must stay
quiet on the public or repo-local text that sits next to it, because a pattern that fires on
ordinary prose gets ignored. Stdlib only. Run with: python tests/test_check_mirror_safety.py
"""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

for _var in [v for v in os.environ if v.startswith("GIT_") and v != "GIT_CEILING_DIRECTORIES"]:
    os.environ.pop(_var)

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import check_mirror_safety as cms  # noqa: E402


def rules(text):
    return [rule for _, rule, _ in cms.findings(text)]


class Patterns(unittest.TestCase):
    def assert_flagged(self, rule, cases):
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(rules(text), [rule], text)

    def assert_clean(self, cases):
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(rules(text), [], text)

    def test_core_and_monorepo_names_fail(self):
        self.assert_flagged("repo", (
            "on p4/264-patch", "the 264-patch branch", "the 262 patch branch", "core/mod/java/Foo.x",
            "core/mod/apex/Bar.cls",
            "core/billing-udd/"))

    def test_java_citations_fail(self):
        self.assert_flagged("java", (
            "FooHandler.java:12", "[Core: BarServer.java]", "see Foo.java"))

    def test_gus_ids_fail(self):
        self.assert_flagged("gus", (
            "open defect W-1234567", "[GUS: W-7654321]", "(W-123456)"))

    def test_internal_gates_fail(self):
        self.assert_flagged("gate", (
            "SOME_FEATURE_GATER decides", "@PermGuard('X.orgHasY')"))

    def test_label_file_citations_fail(self):
        self.assert_flagged("label", (
            "industries-x.xml:1", "shared-labels/en/x.xml:12", "i18n/labels.xml:5"))

    def test_chat_links_fail(self):
        self.assert_flagged("chat", ("https://example.slack.com/archives/C123/p1",))

    def test_the_denylist_matches_private_names_and_only_when_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            deny = Path(tmp) / "deny.txt"
            deny.write_text("# a comment\n\nzzsynthetic-\\d+\nqqfake_repo\n", encoding="utf-8")
            rx, path = cms.load_denylist({cms.DENYLIST_ENV: str(deny)})
            self.assertEqual(path, str(deny))
            with mock.patch.object(cms, "DENY", rx):
                self.assert_flagged("denylist", ("see ZZSynthetic-42 here", "in qqfake_repo"))
                self.assert_clean(("zzsynthetic- is not a match", "ordinary text"))
            self.assert_clean(("see zzsynthetic-42 here",))  # not loaded: structural rules only
            with mock.patch.object(cms, "REPO", Path(tmp)):  # no env, no default file
                self.assertEqual(cms.load_denylist({}), (None, None))
            with self.assertRaises(OSError):  # a mistyped explicit path is an error
                cms.load_denylist({cms.DENYLIST_ENV: str(Path(tmp) / "typo.txt")})
            empty = Path(tmp) / "empty.txt"
            empty.write_text("ok\nfoo|\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                cms.load_denylist({cms.DENYLIST_ENV: str(empty)})
            bad = Path(tmp) / "bad.txt"
            bad.write_text("(unclosed\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bad.txt:1"):
                cms.load_denylist({cms.DENYLIST_ENV: str(bad)})

    def test_main_notes_a_missing_denylist_on_stderr_without_failing(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.md"
            good.write_text("fine\n")
            err, out = io.StringIO(), io.StringIO()
            with mock.patch.object(cms, "REPO", Path(tmp)), \
                    mock.patch.dict(os.environ, {}, clear=False), \
                    mock.patch("sys.stderr", err), mock.patch("sys.stdout", out):
                os.environ.pop(cms.DENYLIST_ENV, None)
                self.assertEqual(cms.main([str(good)]), 0)
            self.assertIn("private denylist not loaded", err.getvalue())
            # The verdict itself says what ran, so a bare "clean" never stands for the full check.
            self.assertIn("clean (structural rules only", out.getvalue())

    def test_platform_behaviour_tags_naming_a_source_fail(self):
        self.assert_flagged("tag", (
            "x [Platform behaviour, traced: core `FooConfigUtil`]",
            "x [Platform behaviour, traced: `BarValidator`]",
            "x [Platform behaviour, traced: core]",
            "x [Platform behaviour, traced in part: `BazHandler`]",
            "x [Platform behaviour, traced; core]", "x [Platform behaviour, traced, core]",
            "x [Platform behaviour, traced; `QuxService`]",
            "x [Platform behavior, traced: `QuxService`]",
            "x [Platform behaviour, traced: `BarValidator`]"))
        self.assert_flagged("repo", ("app/main/core/x/y/java/Z.x",))

    def test_entity_prose_and_wrapped_tags_fail(self):
        self.assert_flagged("entity", ("see Foo.entity.xml for it",))
        self.assert_flagged("core", ("a core trace of x", "Core defines it", "per core", "core-traced",
                                     "[core: x]", "verified against core 264", "[Help; Core: x]", "the Core engineer said"))
        self.assert_flagged("tag", ("x [Help, Platform behaviour, traced: core]", "x [Help; Platform behaviour, traced: core]",
                                    "x [Platform behaviour, traced;\n core]", "x [Help;Platform behaviour, traced: core]",
                                    "x [Help,  Platform behaviour, traced: `FooImpl`]", "x [platform behaviour, traced: core]"))

    def test_dev_guide_contracts_is_a_capture(self):
        self.assertFalse(cms.in_scope_name("docs/%s/264/dev-guide-contracts/x.md" % "salesforce"))

    def test_the_retired_core_tags_fail(self):
        self.assert_flagged("core", (
            "x [Core]", "x [Core: pricing propagation runtime, 264]",
            "x [Core: AssetShare entity orgAccess, 264]",
            "x [Help, Core]", "per Core UDD source", "read in core source", "x [GUS]", "x [Core, criteria]", "x [Core: FooTransformer]", "x [Core: `FooServiceImpl`, 264]"))

    def test_public_and_repo_local_text_passes(self):
        self.assert_clean((
            "[Platform behaviour, traced]", "[Platform behaviour, traced in part]",
            "[Platform behaviour, traced: multiple matching rows only]",
            "[Platform behaviour, traced: 266 only, `@since 266`; not present on 264]",
            "[Platform behaviour, traced: invocable blocklist]",
            "[Platform behaviour, traced: `AssetStatePeriod` rows only]",
            "labels/CustomLabels.labels-meta.xml:42", "[Core](https://example.com)", "cumulusci/core/config", "@lwc/engine-core", "see `tasks/rlm_mcp.py` and `scripts/ai/pr_gate.py`",
            "`ConnectApi.CloneSalesTransactionConnect.cloneSalesTransaction`",
            "the core `erd-data.json`", "a core product with a patch on top", "a 264 patch release and 264 patch notes",
            "up4/ and grep4/ are not depot paths", "Java and JavaScript, app.javascript",
            "Babylon.js and productTile.js are files", "W-2 and W-12345 are not ticket ids",
            "SomeProduct and orgHasSomething are permission names", "a Slack message", "SomeProducts",
            "branch 264-patchwork", "release/264 and preview/266", "docs/%s/264/dev-guide/" % "salesforce"))

    def test_the_allow_marker_exempts_its_own_line_only(self):
        self.assertEqual(rules("W-1234567 mirror-safety: allow"), [])
        self.assertEqual(rules("W-1234567 <!-- mirror-safety: allow -->"), [])
        self.assertEqual(rules("ok mirror-safety: allow\nW-1234567"), ["gus"])

    def test_a_hyphenated_udd_module_path_fails(self):
        self.assert_flagged("repo", ("see core/billing-udd/x", "core/foo-bar-udd/y"))

    def test_wrapped_tags_are_caught_wherever_they_wrap(self):
        self.assert_flagged("tag", ("x [Platform\nbehaviour, traced: core]",
                                    "x [Platform behaviour,\ntraced: `FooImpl`]",
                                    "x [Platform  behaviour , traced: core]"))
        # The finding sits on the line that names the source, so a marker on the opening line
        # does not hide an unmarked continuation, and a marker on that line does.
        wrapped = "x [Platform behaviour, traced; mirror-safety: allow\n core]"
        self.assertEqual([(n, r) for n, r, _ in cms.findings(wrapped)], [(2, "tag")])
        self.assertEqual(rules("x [Platform behaviour, traced;\n core mirror-safety: allow]"), [])

    def test_a_wrapped_tag_records_every_source_name_on_its_own_line(self):
        def at(text):
            return [(n, r) for n, r, _ in cms.findings(text)]
        # A marker on the line of one source name does not hide the other.
        self.assertEqual(at("x [Platform behaviour, traced: core\n `FooImpl` mirror-safety: allow]"),
                         [(1, "tag")])
        self.assertEqual(at("x [Platform behaviour, traced: core\n `FooImpl`]"), [(1, "tag"), (2, "tag")])
        self.assertEqual(at("x [Platform behaviour, traced: `FooImpl`\n and core]"),
                         [(1, "tag"), (2, "tag")])

    def test_wrapped_tags_in_blockquotes_and_comments_are_caught(self):
        self.assert_flagged("tag", ("> x [Platform\n> behaviour, traced: core]",
                                    "> x [Platform behaviour,\n> traced: `FooImpl`]",
                                    "> x [Help,\n> Platform behaviour, traced: core]",
                                    "# x [Platform\n# behaviour, traced: core]",
                                    "// x [Platform behaviour,\n// traced: core]"))
        self.assert_clean(("> x [Platform\n> behaviour, traced]",
                           "> x [Platform behaviour,\n> traced: multiple matching rows only]"))

    def test_a_soft_wrap_does_not_hide_a_rule(self):
        def at(text):
            return [(n, r) for n, r, _ in cms.findings(text)]
        self.assertEqual(at("read in core\nsource"), [(1, "core")])
        self.assertEqual(at("as per\ncore"), [(1, "core")])
        self.assertEqual(at("x [Help,\nCore] y"), [(1, "core")])
        self.assertEqual(at("the 264\npatch branch"), [(1, "repo")])
        # The leads a wrap fix strips: blockquote, comment and list markers.
        self.assertEqual(at("> read in core\n> source"), [(1, "core")])
        self.assertEqual(at("# as per\n# core"), [(1, "core")])
        self.assertEqual(at("- read in core\n  - source"), [(1, "core")])
        # Found once on its own line, not again across the wrap; a marker on every line it
        # spans exempts it, on one of them does not.
        self.assertEqual(at("per core\nper core"), [(1, "core"), (2, "core")])
        # A cross-line match takes no allow marker: a marker on any of its lines does not hide it.
        self.assertEqual(at("mirror-safety: allow; read in core\nsource mirror-safety: allow"),
                         [(1, "core")])
        self.assertEqual(at("read in core mirror-safety: allow\nsource"), [(1, "core")])
        self.assert_clean(("the core\nidea", "a 264\nrelease"))

    def test_a_soft_wrap_survives_trailing_space_and_crlf(self):
        self.assert_flagged("core", ("read in core  \nsource", "read in core\r\nsource",
                                     "read in core \t\r\n> source"))

    def test_a_soft_wrap_does_not_hide_a_denylist_term(self):
        deny = cms._Deny([__import__("re").compile(r"qq\s+fake\s+repo", __import__("re").I)])
        with mock.patch.object(cms, "DENY", deny):
            self.assertEqual([(n, r) for n, r, _ in cms.findings("the qq fake\nrepo name")],
                             [(1, "denylist")])
            self.assertEqual([(n, r) for n, r, _ in cms.findings("ok\n> the qq\n> fake repo")],
                             [(2, "denylist")])
            self.assertEqual([r for _, r, _ in cms.findings("in qq fake repo\nnext", False)],
                             ["denylist"])

    def test_tag_case_and_comma_variants_fail(self):
        self.assert_flagged("tag", ("x [Platform Behaviour, traced: core]",
                                    "x [Platform behaviour, Traced: core]",
                                    "x [Platform behaviour traced: core]",
                                    "x [PLATFORM BEHAVIOUR TRACED: `FooImpl`]"))
        self.assert_clean(("[Platform Behaviour, Traced]", "[Platform behaviour traced]"))

    def test_findings_carry_the_line_number(self):
        self.assertEqual([n for n, _, _ in cms.findings("a\nb\nW-1234567\n")], [3])


class Scope(unittest.TestCase):
    def test_captured_corpora_are_not_scanned_and_the_tool_keeps_only_the_denylist(self):
        corpus = "docs/sales" + "force/264/help/articles/x.md"
        self.assertFalse(cms.in_scope_name(corpus))
        self.assertTrue(cms.in_scope_name("docs/guides/x.md"))
        for own in ("scripts/ai/check_mirror_safety.py", "tests/test_check_mirror_safety.py"):
            self.assertTrue(cms.in_scope_name(own))  # scanned, but only against the denylist
            self.assertIn(own, cms.STRUCTURAL_EXEMPT)
        fixture = b"see W-1234567 and zq-internal-name\n"
        deny = cms._Deny([__import__("re").compile("zq-internal-name")])
        with mock.patch.object(cms, "DENY", deny):
            self.assertEqual([r for _, r, _ in cms.scan_text("tests/test_check_mirror_safety.py", fixture)],
                             ["denylist"])
            self.assertEqual([r for _, r, _ in cms.scan_text("docs/guides/x.md", fixture)], ["denylist"])
        with mock.patch.object(cms, "DENY", None):
            self.assertEqual(list(cms.scan_text("tests/test_check_mirror_safety.py", fixture)), [])
            self.assertEqual([r for _, r, _ in cms.scan_text("docs/guides/x.md", fixture)], ["gus"])

    def test_the_tracked_tree_is_clean(self):
        # Tracked files only, so a developer's untracked scratch file cannot fail this test.
        names = cms.git("ls-files", "-z").split("\0")
        self.assertEqual(list(cms.scan_files([n for n in names if n and cms.in_scope_name(n)])), [])

    def test_the_gate_runs_it_on_every_change(self):
        import pr_gate
        check = next(c for c in pr_gate.CHECKS if c["name"] == "mirror_safety")
        self.assertTrue(check.get("always"))
        self.assertTrue(check.get("gating"))
        self.assertTrue(pr_gate.selects(check, ["any/unlisted/file.md"]))


class Cli(unittest.TestCase):
    def setUp(self):  # main() sets the module-global denylist; keep the real one out of every test
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        empty = Path(tmp.name) / "none.txt"
        empty.write_text("# no patterns\n")
        env = mock.patch.dict(os.environ, {cms.DENYLIST_ENV: str(empty)})
        env.start(), self.addCleanup(env.stop)
        deny = mock.patch.object(cms, "DENY", None)
        deny.start(), self.addCleanup(deny.stop)

    def git(self, cwd, *args):
        subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@example.com",
                        "-c", "user.name=t", "-c", "commit.gpgsign=false", *args],
                       check=True, capture_output=True)

    def test_files_mode_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad, good = Path(tmp) / "bad.md", Path(tmp) / "good.md"
            bad.write_text("ok\nsee W-1234567\n")
            good.write_text("see the Help article\n")
            self.assertEqual(cms.main([str(bad)]), 1)
            self.assertEqual(cms.main([str(good)]), 0)

    def test_base_mode_scans_each_changed_file_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.git(repo, "init", "-q", "-b", "main")
            (repo / "old.md").write_text("an old leak W-1111111\nfine\n")
            (repo / "untouched.md").write_text("an untouched leak W-9999999\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "base")
            self.git(repo, "checkout", "-qb", "feat")
            (repo / "old.md").write_text("an old leak W-1111111\nfine\nnew W-2222222\n")
            (repo / "new.md").write_text("a\nb\nsee p4/x\nok mirror-safety: allow W-3333333\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "change")
            with mock.patch.object(cms, "REPO", repo):
                found = [(p, n, r) for p, n, r, _ in cms.scan_changed("main")]
            # A file the branch changed is reported whole, its old lines included; a file it did
            # not touch is not read at all.
            self.assertEqual(sorted(found), [("new.md", 3, "repo"), ("old.md", 1, "gus"),
                                             ("old.md", 3, "gus")])

    def repo_with(self, tmp, files):
        repo = Path(tmp)
        self.git(repo, "init", "-q", "-b", "main")
        for name, data in files.items():
            (repo / name).write_bytes(data)
        self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "base")
        return repo

    def test_a_non_utf8_byte_does_not_hide_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"latin.md": b"caf\xe9 first\nsee W-1234567\n",
                                        "ff.md": b"\xff\nsee W-7654321\n"})
            with mock.patch.object(cms, "REPO", repo):
                found = [(p, n, r) for p, n, r, _ in cms.scan_files(cms.tracked_scope())]
            self.assertEqual(found, [("ff.md", 2, "gus"), ("latin.md", 2, "gus")])

    def test_binary_files_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"img.bin": b"\0\1 W-1234567\n"})
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual(list(cms.scan_files(cms.tracked_scope())), [])

    def test_untracked_files_are_scanned_but_ignored_ones_are_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            ignore = ".git" + "ignore"
            repo = self.repo_with(tmp, {ignore: b"skip.md\n"})
            (repo / "new.md").write_text("a\nsee W-1234567\n")
            (repo / "skip.md").write_text("W-7654321\n")
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual(cms.tracked_scope(), [ignore, "new.md"])
                self.assertEqual([(p, n) for p, n, _, _ in cms.scan_files(cms.tracked_scope())],
                                 [("new.md", 2)])
                self.assertEqual([(p, n) for p, n, _, _ in cms.scan_changed("main")], [("new.md", 2)])

    def test_a_symlink_to_an_unscanned_target_is_a_finding(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            repo = self.repo_with(tmp, {"real.md": b"fine\n", "untracked-target-dir.md": b"x\n"})
            (repo / "docs").mkdir()
            (Path(outside) / "elsewhere.md").write_text("see W-1234567\n")
            (repo / "untracked.md").write_text("fine\n")
            os.symlink("real.md", repo / "ok-link.md")                      # tracked target
            os.symlink("docs", repo / "dir-link")                           # a folder in the repo
            os.symlink(Path(outside) / "elsewhere.md", repo / "out-link.md")  # outside the repo
            os.symlink("untracked.md", repo / "untracked-link.md")          # untracked target
            os.symlink("nowhere.md", repo / "dangling-link.md")             # no target
            self.git(repo, "add", "ok-link.md", "dir-link")
            with mock.patch.object(cms, "REPO", repo):
                found = sorted((p, r) for p, _, r, _ in cms.scan_files(
                    ["ok-link.md", "dir-link", "out-link.md", "untracked-link.md",
                     "dangling-link.md"]))
                strict = sorted((p, r) for p, _, r, _ in cms.scan_files(["out-link.md"], strict=True))
            self.assertEqual(found, [("dangling-link.md", "symlink"), ("out-link.md", "symlink"),
                                     ("untracked-link.md", "symlink")])
            self.assertEqual(strict, [("out-link.md", "symlink")])

    def test_a_staged_file_replaced_by_a_link_in_the_working_tree_is_still_scanned(self):
        """The staged blob is what a commit takes: a link put in its place locally must not hide it."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"clean.md": b"fine\n", "note.md": b"see W-1234567\n"})
            (repo / "note.md").unlink()
            os.symlink("clean.md", repo / "note.md")  # not staged: the index still holds the text
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual([(p, n) for p, n, _, _ in cms.scan_files(["note.md"], strict=True)],
                                 [("note.md", 1)])
                self.assertEqual([(p, n) for p, n, _, _ in cms.scan_files(cms.tracked_scope())],
                                 [("note.md", 1)])
            self.git(repo, "add", "note.md")  # now the index holds the link itself: nothing to report
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual(list(cms.scan_files(cms.tracked_scope())), [])

    def test_a_citation_removed_only_in_the_working_tree_is_still_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"a.md": b"see W-1234567\n"})
            (repo / "a.md").write_text("clean now\n")  # not staged: the index still holds it
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual([(p, n) for p, n, _, _ in cms.scan_files(cms.tracked_scope())],
                                 [("a.md", 1)])
            self.git(repo, "add", "a.md")
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual(list(cms.scan_files(cms.tracked_scope())), [])

    def test_a_citation_shifted_by_an_unstaged_edit_is_reported_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"a.md": b"see W-1234567\n"})
            (repo / "a.md").write_text("a new first line\nsee W-1234567\n")  # not staged
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual([(p, n) for p, n, _, _ in cms.scan_files(cms.tracked_scope())],
                                 [("a.md", 2)])
            # A second, index-only copy of the same citation is still reported.
            (repo / "b.md").write_text("see W-1234567\nsee W-1234567\n")
            self.git(repo, "add", "b.md")
            (repo / "b.md").write_text("see W-1234567\n")
            with mock.patch.object(cms, "REPO", repo):
                found = [(p, n) for p, n, _, _ in cms.scan_files(["b.md"])]
            self.assertEqual(found, [("b.md", 1), ("b.md", 2)])

    def gitlink_repo(self, tmp):
        """A repo whose index holds a gitlink (`sub`, pointing at an existing commit, so
        `git cat-file --batch` prints a body for it) sorted before a staged text file."""
        repo = self.repo_with(tmp, {"z.md": b"fine\n"})
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True).stdout.strip()
        self.git(repo, "update-index", "--add", "--cacheinfo", f"160000,{head},sub")
        self.git(repo, "commit", "-qm", "gitlink")
        (repo / "z.md").write_text("see W-1234567\n")
        self.git(repo, "add", "z.md")
        (repo / "z.md").write_text("clean now\n")  # the citation is in the index only
        return repo

    def test_a_gitlink_in_the_index_does_not_drop_later_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.gitlink_repo(tmp)
            with mock.patch.object(cms, "REPO", repo):
                blobs = cms.index_blobs(["sub", "z.md"])
            self.assertEqual(blobs.get("z.md"), b"see W-1234567\n")
            self.assertNotIn(b"tree ", blobs.get("sub") or b"")  # a commit's body is not text to scan

    def test_files_mode_on_a_gitlink_path_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.gitlink_repo(tmp).resolve()  # main() resolves the names it is given
            with mock.patch.object(cms, "REPO", repo), mock.patch("sys.stdout", io.StringIO()), \
                    mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cms.main([str(repo / "sub")]), 0)
                self.assertEqual(cms.main([str(repo / "sub"), str(repo / "z.md")]), 1)
                self.assertEqual(cms.main([str(repo / "missing.md")]), 2)

    def test_files_mode_reads_an_untracked_name_with_a_space(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"z.md": b"fine\n"}).resolve()
            (repo / "z.md").write_text("changed\n")  # the tree differs, so the index is read
            (repo / "a b.md").write_text("see W-1234567\n")
            with mock.patch.object(cms, "REPO", repo), mock.patch("sys.stdout", io.StringIO()), \
                    mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cms.main([str(repo / "a b.md")]), 1)

    def test_base_mode_sees_a_file_git_reports_as_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = "".join(f"line {i} of a long enough document\n" for i in range(20))
            repo = self.repo_with(tmp, {"a.md": body.encode()})
            self.git(repo, "checkout", "-qb", "feat")
            self.git(repo, "config", "diff.renames", "copies")
            (repo / "a.md").write_text(body + "one more\n")  # a modified source makes b.md a copy
            (repo / "b.md").write_text(body + "W-1234567\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "copy")
            with mock.patch.object(cms, "REPO", repo):
                found = sorted((p, n) for p, n, _, _ in cms.scan_changed("main"))
            self.assertEqual(found, [("b.md", 21)])

    def test_base_mode_sees_a_wrapped_tag_and_survives_diff_prefix_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"a.md": b"fine\n"})
            self.git(repo, "checkout", "-qb", "feat")
            self.git(repo, "config", "diff.noprefix", "true")
            self.git(repo, "config", "diff.mnemonicPrefix", "true")
            (repo / "a.md").write_text("fine\nx [Platform behaviour, traced;\n core]\nW-1234567\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "change")
            with mock.patch.object(cms, "REPO", repo):
                found = sorted((p, n, r) for p, n, r, _ in cms.scan_changed("main"))
            self.assertEqual(found, [("a.md", 3, "tag"), ("a.md", 4, "gus")])

    def test_base_mode_reports_a_wrapped_tag_when_only_its_opening_line_was_added(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"a.md": b"intro\n core]\n"})
            self.git(repo, "checkout", "-qb", "feat")
            (repo / "a.md").write_text("x [Platform behaviour, traced:\n core]\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "open the tag")
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual([(p, n, r) for p, n, r, _ in cms.scan_changed("main")],
                                 [("a.md", 2, "tag")])

    def test_base_mode_does_not_read_an_untouched_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"old.md": b"see W-1111111\n", "a.md": b"fine\n"})
            self.git(repo, "checkout", "-qb", "feat")
            (repo / "a.md").write_text("fine too\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "touch a")
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual(list(cms.scan_changed("main")), [])

    def test_base_mode_edge_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.git(repo, "init", "-q", "-b", "main")
            (repo / "dir with space").mkdir()
            (repo / "ren.md").write_text("x\n" * 5)
            (repo / "gone.md").write_text("W-1111111\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "base")
            self.git(repo, "checkout", "-qb", "feat")
            self.git(repo, "mv", "ren.md", "ren2.md")
            self.git(repo, "rm", "-q", "gone.md")
            (repo / "dir with space" / "a b.md").write_text("-- gap\n++ b/other.md\nW-4444444\n")
            (repo / "ren2.md").write_text("x\n" * 5 + "W-5555555\n")
            corpus = repo / "docs" / ("sales" + "force") / "264" / "help"
            corpus.mkdir(parents=True)
            (corpus / "c.md").write_text("W-6666666\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "change")
            (repo / "ren2.md").write_text("x\n" * 5 + "W-5555555\nW-7777777\n")  # uncommitted
            with mock.patch.object(cms, "REPO", repo):
                found = sorted((p, n) for p, n, _, _ in cms.scan_changed("main"))
            self.assertEqual(found, [("dir with space/a b.md", 3), ("ren2.md", 6), ("ren2.md", 7)])

    def test_a_byte_order_mark_does_not_disable_the_first_pattern(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "bom.txt"
            f.write_bytes(b"\xef\xbb\xbfzqbomterm\nzqsecond\n")
            rx, _ = cms.load_denylist({cms.DENYLIST_ENV: str(f)})
            self.assertTrue(rx.search("a zqbomterm here"))
            self.assertTrue(rx.search("a zqsecond here"))

    def test_base_mode_reads_staged_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"a.md": b"fine\n"})
            self.git(repo, "checkout", "-qb", "feat")
            (repo / "new.md").write_text("see W-1234567\n")
            self.git(repo, "add", "new.md")
            (repo / "new.md").unlink()  # staged, gone from the working tree
            (repo / "a.md").write_text("fine\nsee W-7654321\n")
            self.git(repo, "add", "a.md")
            (repo / "a.md").write_text("fine\n")  # staged edit, reverted only locally
            with mock.patch.object(cms, "REPO", repo):
                found = sorted((p, n) for p, n, _, _ in cms.scan_changed("main"))
            self.assertEqual(found, [("a.md", 2), ("new.md", 1)])
            # The same citation added in both texts is printed once.
            (repo / "a.md").write_text("fine\nsee W-7654321\n")
            with mock.patch.object(cms, "REPO", repo):
                found = sorted((p, n) for p, n, _, _ in cms.scan_changed("main"))
            self.assertEqual(found, [("a.md", 2), ("new.md", 1)])

    def test_base_mode_keeps_a_wrap_whose_later_line_was_added(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"a.md": b"read in core\n"})
            self.git(repo, "checkout", "-qb", "feat")
            (repo / "a.md").write_text("read in core\nsource\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "wrap")
            with mock.patch.object(cms, "REPO", repo):
                self.assertEqual([(p, n, r) for p, n, r, _ in cms.scan_changed("main")],
                                 [("a.md", 1, "core")])
                with mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                    self.assertEqual(cms.main(["--base", "main"]), 1)

    def test_base_mode_malformed_cat_file_output_is_a_tool_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {"a.md": b"fine\n"})
            with mock.patch.object(cms, "REPO", repo), \
                    mock.patch.object(cms, "index_blobs", side_effect=ValueError("bad header")), \
                    mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cms.main(["--base", "main"]), 2)

    def test_base_mode_ignores_diff_attributes(self):
        with tempfile.TemporaryDirectory() as tmp:
            attrs = ".git" + "attributes"
            repo = self.repo_with(tmp, {attrs: b"*.md -diff\n*.txt binary\n", "a.md": b"fine\n"})
            self.git(repo, "checkout", "-qb", "feat")
            (repo / "a.md").write_text("fine\nsee W-1234567\n")
            (repo / "b.txt").write_text("see W-7654321\n")
            self.git(repo, "add", "."), self.git(repo, "commit", "-qm", "change")
            with mock.patch.object(cms, "REPO", repo):
                found = sorted((p, n) for p, n, _, _ in cms.scan_changed("main"))
            self.assertEqual(found, [("a.md", 2), ("b.txt", 1)])

    def test_text_that_looks_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = self.repo_with(tmp, {
                "nul.md": b"a\0b\nsee W-1234567\n",            # a text extension: scanned
                "u16.txt": "see W-7654321\n".encode("utf-16"),  # a UTF-16 BOM: decoded
                "img.png": b"\0\1 W-1111111\n"}).resolve()   # a true binary: skipped
            with mock.patch.object(cms, "REPO", repo):
                found = [(p, n) for p, n, _, _ in cms.scan_files(cms.tracked_scope())]
                self.assertEqual(found, [("nul.md", 2), ("u16.txt", 1)])
                with mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()) as err:
                    self.assertEqual(cms.main([str(repo / "img.png")]), 2)  # named: fail closed
                self.assertIn("img.png", err.getvalue())

    def test_denylist_edge_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "d.txt"
            f.write_bytes(b"\xff\xfe bad")
            with self.assertRaises(ValueError) as cm:
                cms.load_denylist({cms.DENYLIST_ENV: str(f)})
            self.assertIn("d.txt", str(cm.exception))
            f.write_text("# only a comment\n\n")
            self.assertEqual(cms.load_denylist({cms.DENYLIST_ENV: str(f)}), (None, None))

    def test_base_with_files_is_a_usage_error(self):
        self.assertEqual(cms.main(["--base", "main", "x.md"]), 2)

    def test_a_bad_base_ref_is_a_tool_error(self):
        self.assertEqual(cms.main(["--base", "no/such/ref-xyz"]), 2)



class GateNotice(unittest.TestCase):
    def test_the_gate_surfaces_the_missing_denylist_on_a_pass(self):
        import pr_gate
        check = next(c for c in pr_gate.CHECKS if c["name"] == "mirror_safety")
        out = ("check_mirror_safety: private denylist not loaded; structural rules only (set X).\n"
               "check_mirror_safety: clean\n")
        self.assertEqual(pr_gate.pass_notice(check, out), out.splitlines()[0])
        self.assertEqual(pr_gate.pass_notice(check, "check_mirror_safety: clean\n"), "")
        self.assertEqual(pr_gate.pass_notice({"name": "other"}, out), "")


    def test_the_checker_run_as_the_gate_runs_it_prints_the_notice(self):
        import pr_gate
        check = next(c for c in pr_gate.CHECKS if c["name"] == "mirror_safety")
        with tempfile.TemporaryDirectory() as tmp:
            none = Path(tmp) / "none.txt"
            none.write_text("# no patterns\n")
            good = Path(tmp) / "good.md"
            good.write_text("fine\n")
            env = {k: v for k, v in os.environ.items()}
            env[cms.DENYLIST_ENV] = str(none)
            proc = subprocess.run([sys.executable, str(REPO / "scripts/ai/check_mirror_safety.py"),
                                   str(good)], capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        notice = pr_gate.pass_notice(check, proc.stdout + proc.stderr)
        self.assertIn("private denylist not loaded", notice)


if __name__ == "__main__":
    unittest.main()
