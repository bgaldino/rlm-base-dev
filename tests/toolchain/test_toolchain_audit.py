"""Offline checks for scripts/ai/toolchain_audit.py and the audit doc it serves.

The audit's commands used to sit in markdown table cells beside Expect and Fix cells that
named `pyenv uninstall` and `pipx inject`. An agent took the wrong column and ran what it
held. These tests keep the shape that makes that impossible: every command lives in the
script, every table row names a check the script has, no table cell holds a runnable
command, and nothing the script runs changes the machine.
Stdlib only. Run with: python tests/toolchain/test_toolchain_audit.py
"""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import toolchain_audit as ta  # noqa: E402

DOC = REPO / "skills" / "toolchain" / "references" / "workstation-audit.md"

# Commands that change the machine. The script must run none of them, and no table cell
# in the doc may hold one as a code span (an agent could lift it out and run it).
MUTATING = re.compile(
    r"(?:^|[\s;&|(`])(?:"
    r"pyenv (?:install|uninstall|local|rehash)|pyenv global [^\s;|)]"
    r"|pipx (?:inject|uninject|reinstall|install|uninstall|upgrade|upgrade-shared|runpip|ensurepath)"
    r"|brew (?:upgrade|install|uninstall|reinstall|link|unlink|tab|tap|cleanup|update)"
    r"|pip3? install|-m pip install"
    r"|npm (?:install|i|update|uninstall|ci)\b|sf (?:update|plugins (?:install|update|uninstall))"
    r"|direnv (?:allow|deny|reload)|nvm (?:install|uninstall|alias|reinstall-packages)"
    r"|git (?:switch|checkout|stash|reset|clean|commit|push|config [^-\s]|config --(?:add|unset|global [^-]))"
    r"|rm |mv |update-toolchain\.sh"
    r"|cci (?:task|flow) run (?!validate_setup -o auto_fix false -o auto_fix_robot false)"
    r")"
)
CODE_SPAN = re.compile(r"`([^`]+)`")
# A code span that reads as a command line rather than a value or a name.
MULTI_STEP = re.compile(r"\$\(|;\s|\s\|\s|\\\||&&|\|\|")


def doc_tables():
    """(section, header, cells) for every table body row in the doc's numbered sections."""
    section = header = None
    rows = []
    for line in DOC.read_text().splitlines():
        m = re.match(r"^## (\d)\. ", line)
        if m:
            section = int(m.group(1))
        elif line.startswith("## "):
            section = None
        if not line.startswith("|"):
            header = None
            continue
        if not section or re.match(r"^\|[-|\s]+\|$", line):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]]
        if header is None:
            header = cells[0]
            continue
        rows.append((section, header, cells))
    return rows


class DocShape(unittest.TestCase):
    def test_every_check_has_one_row_in_its_section(self):
        ids = {}
        for section, header, cells in doc_tables():
            m = header == "Check" and re.match(r"^`([a-z0-9-]+)`", cells[0])
            if m:
                ids.setdefault(m.group(1), []).append(section)
        for check in ta.CHECKS:
            self.assertEqual(ids.get(check.id), [check.section],
                             f"{check.id}: needs one row in audit §{check.section}")
        self.assertEqual(set(ids) - {c.id for c in ta.CHECKS}, set(),
                         "rows naming checks the script doesn't have")

    def test_no_table_cell_holds_a_command(self):
        for section, _, cells in doc_tables():
            for cell in cells:
                for span in CODE_SPAN.findall(cell):
                    self.assertIsNone(MUTATING.search(span), f"§{section}: `{span}`")
                    self.assertIsNone(MULTI_STEP.search(span), f"§{section}: `{span}`")

    def test_no_mutating_command_anywhere_in_a_cell(self):
        # Plain prose in a cell can't be lifted as a command; a code span or a bare
        # command name next to arguments can. This catches both.
        for section, _, cells in doc_tables():
            for cell in cells[1:]:
                self.assertIsNone(MUTATING.search(cell.replace("`", " ")),
                                  f"§{section}: {cell[:80]}")

    def test_fenced_blocks_only_run_the_script(self):
        text = DOC.read_text()
        for block in re.findall(r"```[a-z]*\n(.*?)```", text, re.S):
            for line in block.strip().splitlines():
                self.assertTrue(line.startswith("python3 scripts/ai/toolchain_audit.py"),
                                f"fenced line outside the script: {line}")


class ScriptChecks(unittest.TestCase):
    def test_ids_unique_and_sections_known(self):
        ids = [c.id for c in ta.CHECKS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual({c.section for c in ta.CHECKS}, set(ta.SECTIONS))

    def test_commands_are_read_only(self):
        for check in ta.CHECKS:
            cmd = ta.command(check)
            self.assertTrue(cmd, check.id)
            self.assertIsNone(MUTATING.search(cmd), f"{check.id}: {cmd[:80]}")

    def test_mutating_pattern_catches_the_incident(self):
        # The Expect cell that was run named these, with and without arguments.
        for text in ("pyenv uninstall", "pipx inject --force cumulusci -r x",
                     "brew upgrade", "rm -rf x", "pyenv global 3.13.1",
                     "cci task run validate_setup", "cci flow run prepare_rlm_org",
                     "direnv allow", "pipx uninject cumulusci selenium"):
            self.assertIsNotNone(MUTATING.search(text), text)
        for text in ("pyenv global; x", '"$(pyenv global)"', "pipx environment --value X",
                     "git config --get user.signingkey",
                     "cci task run validate_setup -o auto_fix false -o auto_fix_robot false"):
            self.assertIsNone(MUTATING.search(text), text)


def run_main(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            code = ta.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue()


class Selection(unittest.TestCase):
    def test_on_request_runs_only_when_named(self):
        args = type("A", (), {"all": True, "section": [], "check": []})
        self.assertNotIn("ca-direct-probe", [c.id for c in ta.select(args)])
        args.all, args.section = False, [6]
        self.assertNotIn("ca-direct-probe", [c.id for c in ta.select(args)])
        args.check = ["ca-direct-probe"]
        self.assertIn("ca-direct-probe", [c.id for c in ta.select(args)])

    def test_section_keeps_doc_order(self):
        args = type("A", (), {"all": False, "section": [2], "check": []})
        self.assertEqual([c.id for c in ta.select(args)],
                         [c.id for c in ta.CHECKS if c.section == 2])

    def test_list_and_show(self):
        code, out = run_main("--list")
        self.assertEqual(code, 0)
        for check in ta.CHECKS:
            self.assertIn(check.id, out)
        code, out = run_main("--show", "signing")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), ta.command(next(c for c in ta.CHECKS if c.id == "signing")))

    def test_usage_errors(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run_main()[0], 2)
            self.assertEqual(run_main("--show", "nope")[0], 2)
            # 1 means a check timed out or couldn't start, so a typo must not exit 1.
            self.assertEqual(run_main("--check", "nope")[0], 2)
            self.assertEqual(run_main("--check", "signing", "--shell", "no-such-shell-x")[0], 2)
            self.assertEqual(run_main("--check", "signing", "--timeout", "0")[0], 2)


GUIDE = REPO / "docs" / "guides" / "dev-environment-setup.md"


def zshenv_nvm_block():
    """The NVM block of the guide's ~/.zshenv template: from `# NVM —` to the pyenv block."""
    text = GUIDE.read_text()
    start = text.index("# NVM —")
    return text[start:text.index("# pyenv binary", start)]


@unittest.skipUnless(shutil.which("zsh") and shutil.which("direnv"), "needs zsh and direnv")
class NodeChecks(unittest.TestCase):
    """The §3 Node checks run against a scratch HOME: fake Node installs under its ~/.nvm, a
    fake nvm.sh, and a scratch repo whose .envrc is allowed in the scratch HOME's direnv."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "home"
        self.repo = Path(tmp.name).resolve() / "repo"
        self.bin = Path(tmp.name).resolve() / "bin"
        for d in (self.repo, self.bin):
            d.mkdir(parents=True)
        for version in ("v24.0.0", "v26.0.0"):
            node = self.home / ".nvm" / "versions" / "node" / version / "bin" / "node"
            node.parent.mkdir(parents=True)
            node.write_text(f"#!/bin/sh\necho {version}\n")
            node.chmod(0o755)
        (self.repo / ".nvmrc").write_text("24\n")
        # PATH_add of the pinned line's bin dir stands in for .envrc's Node block.
        (self.repo / ".envrc").write_text('PATH_add "$HOME/.nvm/versions/node/v24.0.0/bin"\n')
        self.env = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin"}
        os.symlink(shutil.which("direnv"), self.bin / "direnv")

    def fake_nvm(self, default):
        """nvm.sh in $NVM_DIR whose `default` alias names `default` and resolves to v26.0.0."""
        (self.home / ".nvm" / "nvm.sh").write_text(
            f'nvm_alias() {{ echo {default}; }}\n'
            'nvm() { [ "$1" = version ] && echo v26.0.0; }\n')

    def zshenv(self, nvm_block):
        (self.home / ".zshenv").write_text(
            f'export PATH="{self.bin}:/usr/bin:/bin:$PATH"\n{nvm_block}\n'
            'eval "$(direnv export zsh 2>/dev/null)"\n')
        subprocess.run(["direnv", "allow", str(self.repo)], env=self.env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)

    def run_check(self, check_id):
        check = next(c for c in ta.CHECKS if c.id == check_id)
        return subprocess.run(["zsh", "-c", ta.command(check)], cwd=self.repo, env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              timeout=60).stdout

    def nested(self, out):
        lines = {line.split(":", 1)[0]: line for line in out.splitlines() if ": v" in line}
        repo = next(v for k, v in lines.items() if k.startswith("repo shell"))
        self.assertIn("(.envrc loaded)", repo)
        return repo.split(": ", 1)[1], lines["nested shell"].split(": ", 1)[1]

    def test_nested_shell_fails_on_a_newest_installed_prepend(self):
        # osaka's old line: the nested shell re-prepends the newest Node, and direnv, seeing
        # .envrc already loaded, doesn't put the pinned line back in front.
        self.zshenv('export PATH="$HOME/.nvm/versions/node/$(ls "$HOME/.nvm/versions/node" '
                    '| sort -V | tail -1)/bin:$PATH"')
        repo, nested = self.nested(self.run_check("node-nested-shell"))
        self.assertTrue(repo.startswith("v24.0.0 from ~/.nvm/versions/node/v24.0.0/bin/node;"), repo)
        self.assertTrue(nested.startswith("v26.0.0 from ~/.nvm/versions/node/v26.0.0/bin/node;"), nested)

    def test_nested_shell_passes_on_the_guide_template(self):
        # The template prepends `default` (here v26, the worst case) in a fresh shell, but not
        # in one that inherits a loaded .envrc, so the nested shell's Node dirs are unchanged.
        self.fake_nvm("node")
        self.fake_brew_nvm()
        self.zshenv(zshenv_nvm_block())
        repo, nested = self.nested(self.run_check("node-nested-shell"))
        self.assertTrue(repo.startswith("v24.0.0 from ~/.nvm/versions/node/v24.0.0/bin/node;"), repo)
        self.assertEqual(nested, repo)

    def fake_brew_nvm(self):
        brew = self.bin / "brew"
        brew.write_text(f"#!/bin/sh\n[ \"$*\" = '--prefix nvm' ] && echo '{self.home / '.nvm'}'\n")
        brew.chmod(0o755)

    def test_template_keeps_default_when_no_nvm_node_was_inherited(self):
        # $DIRENV_DIR alone doesn't keep anything: a shell that inherits it without any nvm
        # Node on PATH (a parent that replaced PATH) still gets `default`.
        self.fake_nvm("24")
        self.fake_brew_nvm()
        self.zshenv(zshenv_nvm_block())
        env = dict(self.env, DIRENV_DIR=f"-{self.repo}")
        out = subprocess.run(["zsh", "-c", "command -v node"], cwd="/tmp", env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             timeout=60).stdout.strip()
        self.assertEqual(out, str(self.home / ".nvm/versions/node/v26.0.0/bin/node"))

    def node_ahead_of_nvm(self, bin_dir):
        """A `node` (v26) in `bin_dir`, which ~/.zshenv prepends before the NVM block."""
        bin_dir.mkdir(parents=True)
        (bin_dir / "node").write_text("#!/bin/sh\necho v26.0.0\n")
        (bin_dir / "node").chmod(0o755)
        return f'export PATH="{bin_dir}:$PATH"\n'

    def test_template_keeps_nvm_ahead_of_a_local_bin_node_shim(self):
        # The template prepends ~/.local/bin before the NVM block, and managed workstations
        # keep a tool's `node` shim there (DevBar's). A guard that only skipped the prepend let
        # that shim win in the nested shell (bgaldino-ltmf746, pack 285): the block must move
        # the inherited nvm Node back in front of it, without adding a second copy.
        self.fake_nvm("24")
        self.fake_brew_nvm()
        self.zshenv(self.node_ahead_of_nvm(self.home / ".local" / "bin") + zshenv_nvm_block())
        repo, nested = self.nested(self.run_check("node-nested-shell"))
        self.assertTrue(repo.startswith("v24.0.0 from ~/.nvm/versions/node/v24.0.0/bin/node;"), repo)
        self.assertEqual(nested, repo)

    def test_template_keeps_nvm_ahead_of_a_shim_with_the_installers_nvm(self):
        # One workstation's shape: nvm from nvm's own installer ($NVM_DIR/nvm.sh, no Homebrew
        # nvm) and a ~/.local/bin node shim. The block must find that nvm.sh too, and the
        # reorder must not depend on it.
        self.fake_nvm("24")
        self.zshenv(self.node_ahead_of_nvm(self.home / ".local" / "bin") + zshenv_nvm_block())
        repo, nested = self.nested(self.run_check("node-nested-shell"))
        self.assertTrue(repo.startswith("v24.0.0 from ~/.nvm/versions/node/v24.0.0/bin/node;"), repo)
        self.assertEqual(nested, repo)

    def test_template_keeps_an_inherited_xdg_nvm_dir(self):
        # An nvm installed under $XDG_CONFIG_HOME: .envrc exports that NVM_DIR and puts its Node
        # first. The nested shell must keep the inherited NVM_DIR, so it recognises that Node,
        # rather than resetting NVM_DIR to ~/.nvm and putting Homebrew nvm's default first.
        xdg = self.home / ".config" / "nvm"
        node = xdg / "versions" / "node" / "v24.0.0" / "bin" / "node"
        node.parent.mkdir(parents=True)
        node.write_text("#!/bin/sh\necho v24.0.0-xdg\n")
        node.chmod(0o755)
        (self.repo / ".envrc").write_text(f'export NVM_DIR="{xdg}"\nPATH_add "{node.parent}"\n')
        self.fake_nvm("node")
        self.fake_brew_nvm()
        self.zshenv(self.node_ahead_of_nvm(self.home / ".local" / "bin") + zshenv_nvm_block())
        out = self.run_check("node-nested-shell")
        self.assertIn("nested shell: v24.0.0-xdg from ~/.config/nvm/versions/node/v24.0.0/bin/node;", out)

    def test_template_keeps_nvm_ahead_of_a_homebrew_node(self):
        # `brew shellenv` moves Homebrew's bin first in every shell; a Homebrew `node` there
        # must not win in the nested shell either.
        self.fake_nvm("24")
        self.fake_brew_nvm()
        self.zshenv(self.node_ahead_of_nvm(self.home / "homebrew" / "bin") + zshenv_nvm_block())
        repo, nested = self.nested(self.run_check("node-nested-shell"))
        self.assertEqual(nested, repo)

    def test_nested_shell_shows_a_node_ahead_of_nvm_without_the_template(self):
        # With no NVM block to put nvm's Node back, a `node` prepended before it wins in the
        # nested shell, and the check names its path.
        self.zshenv(self.node_ahead_of_nvm(self.home / ".local" / "bin"))
        repo, nested = self.nested(self.run_check("node-nested-shell"))
        self.assertTrue(repo.startswith("v24.0.0 from ~/.nvm/versions/node/v24.0.0/bin/node;"), repo)
        self.assertTrue(nested.startswith("v26.0.0 from ~/.local/bin/node;"), nested)

    def test_nested_shell_shows_a_duplicate_from_an_unconditional_default_prepend(self):
        # bgaldino-ltmf746's hand-written block: `default` prepended in every shell. Here it's
        # the pinned line, so Node is right, but the nested shell's list gains a second copy.
        self.zshenv('export PATH="$HOME/.nvm/versions/node/v24.0.0/bin:$PATH"')
        repo, nested = self.nested(self.run_check("node-nested-shell"))
        self.assertEqual(nested.split(";")[0], repo.split(";")[0])
        dirs = lambda out: out.split("on PATH:", 1)[1].split()
        self.assertEqual(len(dirs(nested)), len(dirs(repo)) + 1, (repo, nested))

    def test_template_block_is_idempotent(self):
        # Run twice in one shell (a nested shell of a nested shell), the block leaves the
        # inherited nvm Node dir in front, once, and the rest of PATH in order, empty entries
        # (the current directory) included.
        self.fake_nvm("24")
        self.fake_brew_nvm()
        block = self.home / "block.sh"
        block.write_text(zshenv_nvm_block())
        nvm24 = self.home / ".nvm/versions/node/v24.0.0/bin"
        nvm26 = self.home / ".nvm/versions/node/v26.0.0/bin"
        # A package's bin dir under an nvm version, ahead of the Node bin: not the one to keep.
        pkg = self.home / ".nvm/versions/node/v24.0.0/lib/node_modules/pkg/bin"
        pkg.mkdir(parents=True)
        env = dict(self.env, DIRENV_DIR=f"-{self.repo}",
                   PATH=f":/opt/x:{pkg}:{nvm24}::{self.bin}:/usr/bin:/bin:{nvm26}")
        for shell in ("zsh", "sh"):
            out = subprocess.run([shell, "-c", f'. "{block}"; . "{block}"; echo "$PATH"'],
                                 env=env, stdout=subprocess.PIPE, text=True, check=True,
                                 timeout=60).stdout.strip()
            self.assertEqual(out, f"{nvm24}::/opt/x:{pkg}::{self.bin}:/usr/bin:/bin:{nvm26}", shell)

    def test_nvm_default_names_a_chain_ending_in_system_without_a_system_node(self):
        # `nvm version default` says N/A with no node outside nvm; the alias's literal end is the
        # owner's choice, and the row must show it.
        self.zshenv("")
        (self.home / ".nvm" / "nvm.sh").write_text(
            'nvm_alias() { echo mine; }\nnvm_resolve_alias() { echo system; }\n'
            'nvm() { [ "$1" = version ] && echo N/A; }\n')
        self.assertIn("default -> mine -> system", self.run_check("nvm-default"))

    def test_nvm_default_shows_the_alias_and_what_it_resolves_to(self):
        self.zshenv("")
        self.assertIn("nvm not found", self.run_check("nvm-default"))
        self.fake_nvm("node")
        out = self.run_check("nvm-default")
        self.assertIn(".nvmrc: 24", out)
        self.assertIn("default -> node -> v26.0.0", out)
        self.assertIn("~/.zshenv's cache: none", out)
        cache = self.home / ".cache" / "nvm-default-version"
        cache.parent.mkdir()
        cache.write_text(f"{self.home / '.nvm'}\nv24.0.0\n")
        self.assertIn("~/.zshenv's cache: v24.0.0 for ~/.nvm\n", self.run_check("nvm-default"))
        # A change the cache hasn't caught up with yet (an `nvm alias default` in a repo shell,
        # whose nested shells skip the lookup) is marked, not reported as the current state.
        # Installs predate the cache, so only the alias change below can mark it.
        t = time.time()
        os.utime(self.home / ".nvm" / "versions" / "node", (t - 120, t - 120))
        os.utime(cache, (t - 60, t - 60))
        self.assertIn("~/.zshenv's cache: v24.0.0 for ~/.nvm\n", self.run_check("nvm-default"))
        (self.home / ".nvm" / "alias").mkdir()
        (self.home / ".nvm" / "alias" / "default").write_text("node\n")
        self.assertIn("~/.zshenv's cache: v24.0.0 for ~/.nvm (outdated: the next shell not "
                      "started from a repo shell looks it up again)", self.run_check("nvm-default"))


class ZshenvCache(unittest.TestCase):
    """The `~/.zshenv` template's cache of its `nvm version default` lookup, in a fresh shell
    outside any repo (no direnv involved) under a scratch HOME with fake Node installs.
    Skipped where the shell isn't installed (setUp, so the sh subclass doesn't need zsh)."""

    SHELL = "zsh"

    def setUp(self):
        if not shutil.which(self.SHELL):
            self.skipTest(f"needs {self.SHELL}")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "home"
        for version in ("v24.0.0", "v26.0.0"):
            node = self.home / ".nvm" / "versions" / "node" / version / "bin" / "node"
            node.parent.mkdir(parents=True)
            node.write_text(f"#!/bin/sh\necho {version}\n")
            node.chmod(0o755)
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}

    def fake_nvm_lookup(self, answer):
        """nvm.sh whose `nvm version default` logs each lookup to ~/lookups and answers what
        ~/answer holds; with $FAKE_CHANGE set it also runs `nvm alias default` meanwhile."""
        (self.home / "answer").write_text(answer + "\n")
        (self.home / ".nvm" / "alias").mkdir(exist_ok=True)
        (self.home / ".nvm" / "nvm.sh").write_text(
            'nvm() {\n  [ "$1" = version ] || return 1\n  echo x >> "$HOME/lookups"\n'
            '  [ -z "${FAKE_CHANGE:-}" ] || { sleep 1; touch "$NVM_DIR/alias/default"; }\n'
            '  cat "$HOME/answer"\n}\n')
        (self.home / ".zshenv").write_text(zshenv_nvm_block())

    def fresh_shell(self, **env):
        """`node` in a fresh shell outside the repo, and how many lookups have run so far.
        zsh sources ~/.zshenv itself; sh is told to."""
        script = "command -v node || :" if self.SHELL == "zsh" else '. "$HOME/.zshenv"; command -v node || :'
        run = subprocess.run([self.SHELL, "-c", script], cwd="/tmp", env=dict(self.env, **env),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        lookups = self.home / "lookups"
        return run.stdout.strip(), len(lookups.read_text().splitlines()) if lookups.exists() else 0

    def node_path(self, version):
        return str(self.home / ".nvm/versions/node" / version / "bin/node")

    def backdate_cache(self):
        """Give the cache an mtime a minute ago, so what changes next is newer than it."""
        t = time.time() - 60
        os.utime(self.home / ".cache" / "nvm-default-version", (t, t))

    def test_template_caches_the_default_lookup(self):
        self.fake_nvm_lookup("v26.0.0")
        self.assertEqual(self.fresh_shell(), (self.node_path("v26.0.0"), 1))
        self.assertEqual(self.fresh_shell(), (self.node_path("v26.0.0"), 1))
        # nvm would now answer otherwise, but nothing it reads has changed: still the cache.
        (self.home / "answer").write_text("v24.0.0\n")
        self.assertEqual(self.fresh_shell(), (self.node_path("v26.0.0"), 1))
        # `nvm alias default 24` writes $NVM_DIR/alias/default.
        self.backdate_cache()
        (self.home / ".nvm" / "alias" / "default").write_text("24\n")
        self.assertEqual(self.fresh_shell(), (self.node_path("v24.0.0"), 2))
        self.assertEqual(self.fresh_shell(), (self.node_path("v24.0.0"), 2))
        self.assertEqual(os.listdir(self.home / ".cache"), ["nvm-default-version"],
                         "the lookup left a temporary file behind")

    def test_template_looks_up_again_after_an_install_or_for_another_nvm_dir(self):
        self.fake_nvm_lookup("v26.0.0")
        self.assertEqual(self.fresh_shell()[1], 1)
        self.backdate_cache()
        (self.home / ".nvm/versions/node/v26.1.0").mkdir()
        self.assertEqual(self.fresh_shell()[1], 2)
        self.assertEqual(self.fresh_shell()[1], 2)
        (self.home / ".cache" / "nvm-default-version").write_text("/somewhere/else/.nvm\nv26.0.0\n")
        self.assertEqual(self.fresh_shell(), (self.node_path("v26.0.0"), 3))

    def test_template_looks_up_again_for_a_cached_value_that_isnt_a_version(self):
        self.fake_nvm_lookup("v26.0.0")
        self.assertEqual(self.fresh_shell()[1], 1)
        # Each value is written after every install and alias change, so the cache is fresh
        # and only the value check can send the shell to nvm.
        cache = self.home / ".cache" / "nvm-default-version"
        for n, bad in enumerate(("../../../v24.0.0", "v24.0.0/../../v24.0.0", "24"), start=2):
            cache.write_text(f"{self.home / '.nvm'}\n{bad}\n")
            self.assertEqual(self.fresh_shell(), (self.node_path("v26.0.0"), n), bad)

    def test_template_keeps_a_cached_answer_that_names_no_install(self):
        # `N/A` (no `default` alias yet) and `system` are answers too: kept, so the shell
        # doesn't pay the lookup again, and nothing is prepended, as after a fresh lookup.
        self.fake_nvm_lookup("v26.0.0")
        self.assertEqual(self.fresh_shell()[1], 1)
        cache = self.home / ".cache" / "nvm-default-version"
        for value in ("N/A", "system"):
            cache.write_text(f"{self.home / '.nvm'}\n{value}\n")
            node, lookups = self.fresh_shell()
            # A system node (/usr/bin/node in the Docker image) may still answer.
            self.assertFalse(node.startswith(str(self.home)), (value, node))
            self.assertEqual(lookups, 1, value)

    def test_template_counts_a_change_made_during_the_lookup(self):
        # The alias changes while the lookup runs, so its answer may predate the change: the
        # cache is stamped with the time the lookup started, and the next shell looks again.
        self.fake_nvm_lookup("v26.0.0")
        self.assertEqual(self.fresh_shell(FAKE_CHANGE="1")[1], 1)
        self.assertEqual(self.fresh_shell()[1], 2)
        self.assertEqual(self.fresh_shell()[1], 2)

    def test_template_still_prepends_default_without_a_cache(self):
        # A cache dir that can't be created (here a file stands in its way) costs the lookup
        # in every shell, nothing else.
        self.fake_nvm_lookup("v26.0.0")
        (self.home / "not-a-dir").write_text("")
        env = {"XDG_CACHE_HOME": str(self.home / "not-a-dir")}
        self.assertEqual(self.fresh_shell(**env), (self.node_path("v26.0.0"), 1))
        self.assertEqual(self.fresh_shell(**env), (self.node_path("v26.0.0"), 2))

    @unittest.skipIf(os.geteuid() == 0, "root writes to a read-only dir")
    def test_template_survives_a_cache_dir_it_cant_write(self):
        # An existing ~/.cache it can't write (one a sudo run left owned by root): the shell
        # must neither exit nor print, and still gets `default`. A failed redirect on a
        # special builtin (`: > file`) would make sh exit here.
        self.fake_nvm_lookup("v26.0.0")
        cache_dir = self.home / ".cache"
        cache_dir.mkdir()
        cache_dir.chmod(0o555)
        self.addCleanup(cache_dir.chmod, 0o755)
        run = subprocess.run([self.SHELL, "-c", '. "$HOME/.zshenv"; command -v node'], cwd="/tmp",
                             env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, timeout=60)
        self.assertEqual((run.returncode, run.stdout.strip(), run.stderr),
                         (0, self.node_path("v26.0.0"), ""))
        self.assertEqual(os.listdir(cache_dir), [])


class ZshenvCacheSh(ZshenvCache):
    """The same, with the block sourced by sh (dash, or bash as sh), which a startup file
    shared with another shell, or a script that sources it, runs it under."""

    SHELL = "sh"


class ZshenvCacheDash(ZshenvCache):
    """The same under dash, Debian's and Ubuntu's sh. macOS's sh is bash, which doesn't exit
    on a failed redirect of a special builtin, so the read-only cache dir test needs dash."""

    SHELL = "dash"


class SetupUiVenv(unittest.TestCase):
    """The setup-ui-venv check names a main checkout without `.venv-ui`, whichever checkout runs it."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = {k: v for k, v in os.environ.items()
                    if k != "RLM_SETUP_UI_PYTHON" and not k.startswith("GIT_")}
        self.env.update(HOME=str(self.tmp), GIT_CONFIG_NOSYSTEM="1")
        self.main, self.other = self.tmp / "main", self.tmp / "other"
        for name in ("tasks/setup_ui_utils.py", "scripts/ai/gate_python.py", "scripts/build_harness/harness/failure.py"):
            (self.main / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / name, self.main / name)
        for args in (["init", "-q", str(self.main)],
                     ["-C", str(self.main), "add", "-A"],
                     ["-C", str(self.main), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                      "commit", "-q", "-m", "x"],
                     ["-C", str(self.main), "worktree", "add", "-q", str(self.other)]):
            subprocess.run(["git", *args], env=self.env, check=True, capture_output=True, timeout=60)

    def said(self, repo, **env):
        check = next(c for c in ta.CHECKS if c.id == "setup-ui-venv")
        proc = subprocess.run([ta.pick_shell(None), "-c", ta.command(check)], cwd=repo, env={**self.env, **env},
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
        return proc.stdout

    def test_a_main_checkout_without_one_is_named(self):
        for repo in (self.main, self.other):
            self.assertEqual(self.said(repo), "missing: ~/main/.venv-ui\n")

    def test_a_worktree_with_its_own_does_not_hide_it(self):
        (self.other / ".venv-ui").mkdir()
        self.assertEqual(self.said(self.other), "missing: ~/main/.venv-ui\n")

    def test_a_clone_with_its_git_data_elsewhere_is_named_itself(self):
        (self.tmp / "metadata").mkdir()
        subprocess.run(["git", "clone", "-q", "--separate-git-dir", str(self.tmp / "metadata" / "store"),
                        str(self.main), str(self.tmp / "separate")], env=self.env, check=True, capture_output=True, timeout=60)
        self.assertEqual(self.said(self.tmp / "separate"), "missing: ~/separate/.venv-ui\n")

    def test_nothing_is_said_of_a_folder_that_is_no_checkout(self):
        shutil.copytree(self.main, self.tmp / "copy", ignore=shutil.ignore_patterns(".git"))
        (self.tmp / "empty").mkdir()
        self.assertEqual(self.said(self.tmp / "copy"), "")
        self.assertEqual(self.said(self.tmp / "empty"), "")

    def test_nothing_is_said_when_it_is_there_or_another_interpreter_is_named(self):
        self.assertEqual(self.said(self.main, RLM_SETUP_UI_PYTHON="/other/python"), "")
        (self.main / ".venv-ui").mkdir()
        self.assertEqual(self.said(self.main), "")
        self.assertEqual(self.said(self.other), "")


class Run(unittest.TestCase):
    # /bin/sh, not pick_shell(None): these tests are about run()'s timeout and process
    # group handling, and their commands are POSIX. zsh -c still sources ~/.zshenv, which
    # on a workstation can take longer than the 1s timeouts below, so the check timed out
    # before its first echo and the test failed there but passed on CI.
    SHELL = "/bin/sh"

    def run_one(self, command, timeout=30, grace=ta.HELD_OUTPUT_GRACE):
        check = ta.Check(1, "probe", "Probe", command=command)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = ta.run(check, self.SHELL, str(REPO), timeout, grace=grace)
        return ok, out.getvalue()

    @staticmethod
    def alive(pid):
        """Running, not just present. os.kill(pid, 0) succeeds for a killed child that
        isn't fully gone: a zombie (Z) under a PID 1 that doesn't reap (some containers),
        and, while the reaper releases it, a dead task (X). Counting X as running made
        wait_gone flake on Linux CI right after the kill."""
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        if os.path.isdir("/proc/self"):
            # procfs is the authority: a missing entry is a task released since kill().
            # Any other read or parse failure proves nothing, so ask ps instead.
            try:
                with open(f"/proc/{pid}/stat") as f:
                    return f.read().rsplit(")", 1)[1].split()[0] not in ("Z", "X")
            except (FileNotFoundError, ProcessLookupError):
                return False
            except (OSError, IndexError):
                pass
        # No procfs (macOS), or procfs couldn't say: ask ps.
        try:
            stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return True
        return bool(stat) and stat[0] not in "ZX"

    def wait_gone(self, pid):
        # A process that stopped running doesn't come back: decide on the sample that
        # saw it stop, not on a second one.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if not self.alive(pid):
                return True
            time.sleep(0.05)
        return False

    def test_output_and_exit_status_are_evidence(self):
        ok, out = self.run_one('printf one; echo two >&2; echo "cwd=$(pwd)"; exit 3')
        self.assertTrue(ok)
        lines = out.splitlines()
        self.assertEqual(lines[0], "== §1 probe: Probe")
        self.assertIn("two", out)
        # The shell can report a logical path (macOS links /var to /private/var), so
        # compare resolved paths on both sides.
        cwd = next(line[len("cwd="):] for line in lines if line.startswith("cwd="))
        self.assertEqual(Path(cwd).resolve(), REPO.resolve())
        self.assertEqual(lines[-1], "[exit 3]")

    def test_timeout_is_reported(self):
        ok, out = self.run_one("echo started; sleep 5", timeout=1)
        self.assertFalse(ok)
        self.assertIn("started", out)
        self.assertIn("[timeout after 1s]", out)

    def test_timeout_stops_what_the_shell_started(self):
        # A grandchild (npm, cci, a fresh zsh) must not outlive a timed-out check.
        ok, out = self.run_one('sleep 30 & echo "child=$!"; wait', timeout=1)
        self.assertFalse(ok)
        pid = int(next(l for l in out.splitlines() if l.startswith("child="))[6:])
        self.assertTrue(self.wait_gone(pid), "the background sleep survived the timeout")

    def test_interrupt_stops_the_check_group(self):
        # The group runs in its own session, so Ctrl-C at the terminal never reaches it:
        # run() has to stop it before the KeyboardInterrupt leaves.
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = os.path.join(tmp, "pid")
            real = ta.time.monotonic
            calls = []

            def interrupt_in_loop():
                calls.append(1)
                if len(calls) > 1 and os.path.exists(pidfile) and os.path.getsize(pidfile):
                    raise KeyboardInterrupt
                return real()

            ta.time.monotonic = interrupt_in_loop
            try:
                with self.assertRaises(KeyboardInterrupt):
                    self.run_one(f'sleep 30 & echo $! > "{pidfile}"; wait', timeout=60)
            finally:
                ta.time.monotonic = real
            with open(pidfile) as f:
                pid = int(f.read())
        self.assertTrue(self.wait_gone(pid), "the background sleep survived the interrupt")

    def test_output_held_after_the_shell_exits_is_stopped(self):
        # A background job from a startup file can hold the output open after the shell
        # exits; the check ends after the grace period, not at the timeout.
        start = time.monotonic()
        ok, out = self.run_one('sleep 30 & echo "child=$!"; exit 4', timeout=60, grace=1)
        self.assertTrue(ok)
        self.assertLess(time.monotonic() - start, 20)
        self.assertIn("[exit 4; stopped what it left holding its output", out)
        pid = int(next(l for l in out.splitlines() if l.startswith("child="))[6:])
        self.assertTrue(self.wait_gone(pid))


if __name__ == "__main__":
    unittest.main()
