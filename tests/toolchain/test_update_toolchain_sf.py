#!/usr/bin/env python3
"""update-toolchain.sh step 4 updates the `sf` that runs, and names every other copy on PATH.

The step used to take its npm branch whenever an npm copy existed, so with a standalone install
first on PATH it updated the npm copy (which never ran), skipped the standalone, and logged the
standalone's unchanged version as "now" (todo 243). This runs the script's own step-4 block, cut
from the file, under bash with `set -euo pipefail`, against stub `npm` and `sf` installs on a
controlled PATH. No real sf, npm or network. Stdlib only.

Run with: python tests/toolchain/test_update_toolchain_sf.py
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "bash" / "update-toolchain.sh"
BASH = shutil.which("bash", path="/bin:/usr/bin") or "bash"
#: The only external tools step 4 runs besides npm and sf (printf is a bash builtin). They are
#: linked into a private directory so PATH never includes a system bin directory: the Docker
#: image installs a real sf in /usr/bin, which a no-sf case would otherwise find and update.
TOOLS = ("head", "cut", "tr")
SYSTEM_BINS = {"/bin", "/usr/bin", "/usr/local/bin", "/sbin", "/usr/sbin", "/opt/homebrew/bin"}


def step4():
    """The script's step-4 block, from its header up to step 5's."""
    text = SCRIPT.read_text(encoding="utf-8")
    m = re.search(r"^# ── 4\. sf CLI.*?(?=^# ── 5\.)", text, re.M | re.S)
    if not m:
        raise AssertionError("step 4 (`# ── 4. sf CLI`) not found before step 5 in update-toolchain.sh")
    return m.group(0)


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class UpdateToolchainSf(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.calls = self.tmp / "calls.log"
        self.calls.touch()
        self.tools = self.tmp / "system-tools"
        self.tools.mkdir()
        for tool in TOOLS:
            found = shutil.which(tool, path="/usr/bin:/bin")
            self.assertTrue(found, f"{tool} not found in /usr/bin or /bin")
            (self.tools / tool).symlink_to(found)

    def npm_prefix(self, name, sf=True):
        """An nvm-style Node prefix whose bin/sf is a symlink into lib/node_modules, like npm makes."""
        prefix = self.tmp / name
        (prefix / "bin").mkdir(parents=True)
        if sf:
            run = executable(prefix / "lib/node_modules/@salesforce/cli/bin/run.js",
                             f'[ "$1" = --version ] && echo "@salesforce/cli/2.150.0 {name}" && exit 0\n'
                             f'echo "sf $* ({name})" >> "{self.calls}"\n')
            (prefix / "bin" / "sf").symlink_to(run)
        return prefix

    def npm_tool(self, prefix):
        """A stub `npm` whose global prefix is `prefix`; it records installs instead of running them."""
        return executable(self.tmp / "tools" / "npm",
                          f'[ "$1" = prefix ] && echo "{prefix}" && exit 0\n'
                          f'[ "$1" = root ] && echo "{prefix}/lib/node_modules" && exit 0\n'
                          f'echo "npm $*" >> "{self.calls}"\n').parent

    def standalone(self, name):
        return executable(self.tmp / name / "bin" / "sf",
                          f'[ "$1" = --version ] && echo "@salesforce/cli/2.140.0 {name}" && exit 0\n'
                          f'echo "sf $* ({name})" >> "{self.calls}"\n').parent

    def homebrew(self):
        """A Homebrew-style sf (bin -> Cellar, opt -> Cellar) plus a stub `brew` in tmp/tools that
        reports its opt prefix. Returns the Homebrew bin dir."""
        root = self.tmp / "homebrew"
        cellar = root / "Cellar" / "sf" / "2.145.0"
        executable(cellar / "bin" / "sf",
                   '[ "$1" = --version ] && echo "@salesforce/cli/2.145.0 brew" && exit 0\n'
                   f'echo "sf $* (brew)" >> "{self.calls}"\n')
        (root / "opt").mkdir(parents=True)
        (root / "opt" / "sf").symlink_to(cellar)
        (root / "bin").mkdir()
        (root / "bin" / "sf").symlink_to(cellar / "bin" / "sf")
        executable(self.tmp / "tools" / "brew",
                   f'[ "$1" = --prefix ] && [ "$2" = sf ] && echo "{root}/opt/sf" && exit 0\nexit 1\n')
        return root / "bin"

    def run_step(self, *path_dirs):
        prelude = ('set -euo pipefail\nNEW_NODE=v24.0.0\nSTEP_FAILED=()\n'
                   'log() { printf "LOG %s\\n" "$*"; }\nwarn() { printf "WARN %s\\n" "$*"; }\n'
                   'fail_later() { warn "$*"; STEP_FAILED+=("$*"); }\n'
                   'node_settle() { echo NODE_SETTLE; }\n')   # step 3's, tested in test_update_toolchain_node.py
        dirs = [str(d) for d in path_dirs] + [str(self.tools)]
        self.assertFalse(SYSTEM_BINS & set(dirs), "a system bin dir would expose a real sf")
        env = {"PATH": os.pathsep.join(dirs), "HOME": str(self.tmp)}
        proc = subprocess.run([BASH, "-c", prelude + step4()], env=env, capture_output=True,
                              text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc.stdout, self.calls.read_text().splitlines()

    def test_the_harness_path_exposes_no_sf_but_the_stubs(self):
        # The no-sf cases must see no sf at all, wherever the suite runs (the Docker image has
        # one in /usr/bin): with only the tool links on PATH, `type -ap sf` finds nothing.
        proc = subprocess.run([BASH, "-c", "type -ap sf; exit 0"], capture_output=True, text=True,
                              env={"PATH": str(self.tools), "HOME": str(self.tmp)}, timeout=30)
        self.assertEqual(proc.stdout.strip(), "")

    def test_npm_sf_first_is_updated_through_npm(self):
        prefix = self.npm_prefix("node24")
        # Reach the npm bin through a symlinked alias: `-ef` must still see the same file.
        alias = self.tmp / "alias-bin"
        alias.symlink_to(prefix / "bin")
        out, calls = self.run_step(self.npm_tool(prefix), alias)
        self.assertEqual(calls, ["npm install -g @salesforce/cli@latest"])
        self.assertEqual(out.split()[-1], "NODE_SETTLE", "step 3's alias move runs last, once sf is in place")
        self.assertNotIn("WARN", out)

    def test_standalone_first_is_updated_with_sf_update_and_the_npm_copy_is_named(self):
        prefix = self.npm_prefix("node24")
        standalone = self.standalone("aisuite")
        out, calls = self.run_step(self.npm_tool(prefix), standalone, prefix / "bin")
        self.assertEqual(calls, ["sf update (aisuite)"], "the npm copy must not be updated instead")
        self.assertIn(f"installer-based install at {standalone / 'sf'}", out)
        self.assertRegex(out, r"WARN sf CLI: other copies on PATH were not updated by this step: "
                              + re.escape(str(prefix / "bin" / "sf")) + r" —")

    def test_the_warning_says_how_to_update_each_kind_of_copy(self):
        prefix = self.npm_prefix("node24")
        standalone = self.standalone("aisuite")
        out, _ = self.run_step(self.npm_tool(prefix), prefix / "bin", standalone)
        warn = next(ln for ln in out.splitlines() if ln.startswith("WARN sf CLI: other copies"))
        self.assertIn("`<its path> update`", warn)
        self.assertIn("`npm install -g @salesforce/cli` under the Node that owns it", warn)
        self.assertIn("More than one `sf` install", warn)
        self.assertNotIn("Homebrew", warn, "no Homebrew copy is listed")

    def test_a_homebrew_copy_behind_npm_is_said_to_be_upgraded_by_brew(self):
        prefix = self.npm_prefix("node24")
        hb_bin = self.homebrew()
        out, calls = self.run_step(self.npm_tool(prefix), prefix / "bin", hb_bin)
        self.assertEqual(calls, ["npm install -g @salesforce/cli@latest"])
        warn = next(ln for ln in out.splitlines() if ln.startswith("WARN sf CLI: other copies"))
        self.assertIn(f"the Homebrew one ({hb_bin / 'sf'}) is upgraded by step 1's brew upgrade "
                      "when that succeeds (and sf isn't pinned)", warn)

    def test_a_homebrew_sf_first_is_left_to_brew_not_sf_update(self):
        prefix = self.npm_prefix("node24")
        hb_bin = self.homebrew()
        out, calls = self.run_step(self.npm_tool(prefix), hb_bin, prefix / "bin")
        self.assertEqual(calls, [], "neither `sf update` nor npm reaches a Homebrew sf")
        self.assertIn(f"Homebrew install at {hb_bin / 'sf'} — upgraded by step 1's brew upgrade when "
                      "that succeeds (and sf isn't pinned), now @salesforce/cli/2.145.0", out)
        self.assertNotIn("installer-based", out)

    def test_brew_without_a_homebrew_sf_still_updates_a_standalone(self):
        # brew prints the opt path of an uninstalled formula: that file doesn't exist, so `-ef`
        # must keep a standalone out of the Homebrew branch.
        executable(self.tmp / "tools" / "brew",
                   f'[ "$1" = --prefix ] && echo "{self.tmp}/no-homebrew/opt/sf" && exit 0\nexit 1\n')
        standalone = self.standalone("aisuite")
        out, calls = self.run_step(self.tmp / "tools", standalone)
        self.assertEqual(calls, ["sf update (aisuite)"])
        self.assertNotIn("Homebrew", out)

    def test_brew_without_a_homebrew_sf_names_no_homebrew_copy(self):
        # With brew present HB_SF is set; only `-ef` keeps a standalone copy from being called Homebrew.
        executable(self.tmp / "tools" / "brew",
                   f'[ "$1" = --prefix ] && echo "{self.tmp}/no-homebrew/opt/sf" && exit 0\nexit 1\n')
        prefix = self.npm_prefix("node24")
        standalone = self.standalone("aisuite")
        out, _ = self.run_step(self.npm_tool(prefix), prefix / "bin", standalone)
        warn = next(ln for ln in out.splitlines() if ln.startswith("WARN sf CLI: other copies"))
        self.assertIn(str(standalone / "sf"), warn)
        self.assertNotIn("Homebrew", warn)

    def test_a_failing_brew_still_updates_a_standalone(self):
        executable(self.tmp / "tools" / "brew", "exit 1\n")
        standalone = self.standalone("aisuite")
        out, calls = self.run_step(self.tmp / "tools", standalone)
        self.assertEqual(calls, ["sf update (aisuite)"], "a failing brew must not end the step")

    def test_no_sf_installs_through_npm(self):
        prefix = self.npm_prefix("node24", sf=False)
        out, calls = self.run_step(self.npm_tool(prefix), prefix / "bin")
        self.assertEqual(calls, ["npm install -g @salesforce/cli@latest"])
        self.assertIn("WARN sf not found on PATH for v24.0.0", out)

    def test_a_stale_copy_later_on_path_is_named_once(self):
        current, stale = self.npm_prefix("node24"), self.npm_prefix("node24-old")
        out, calls = self.run_step(self.npm_tool(current), current / "bin", stale / "bin",
                                   stale / "bin")
        self.assertEqual(calls, ["npm install -g @salesforce/cli@latest"])
        warns = [ln for ln in out.splitlines() if ln.startswith("WARN sf CLI: other copies")]
        self.assertEqual(len(warns), 1, out)
        self.assertEqual(warns[0].count(str(stale / "bin" / "sf")), 1, warns[0])
        self.assertNotIn(str(current / "bin" / "sf") + " ", warns[0].split("by this step:")[1])

    def test_an_unavailable_npm_still_updates_a_standalone(self):
        # A plain `X="$(failing npm)"` assignment ends the script under `set -e`; the step must
        # carry on and update the standalone with `sf update`, as it did before.
        npm = executable(self.tmp / "tools" / "npm", "exit 1\n").parent
        standalone = self.standalone("aisuite")
        out, calls = self.run_step(npm, standalone)
        self.assertEqual(calls, ["sf update (aisuite)"])
        self.assertNotIn("WARN", out)

    def test_one_copy_reached_through_a_symlinked_dir_is_named_once(self):
        current, stale = self.npm_prefix("node24"), self.npm_prefix("node24-old")
        alias = self.tmp / "stale-alias"
        alias.symlink_to(stale / "bin")
        out, _ = self.run_step(self.npm_tool(current), current / "bin", stale / "bin", alias)
        warns = [ln for ln in out.splitlines() if ln.startswith("WARN sf CLI: other copies")]
        self.assertEqual(len(warns), 1, out)
        listed = warns[0].split("by this step: ", 1)[1].split(" — ", 1)[0].split(" ")
        self.assertEqual(listed, [str(stale / "bin" / "sf")], warns[0])

    def test_a_failed_install_with_no_sf_is_reported_not_fatal(self):
        prefix = self.npm_prefix("node24", sf=False)
        npm = executable(self.tmp / "tools" / "npm",
                         f'[ "$1" = prefix ] && echo "{prefix}" && exit 0\nexit 1\n').parent
        out, _ = self.run_step(npm, prefix / "bin")
        self.assertIn("WARN sf CLI install failed", out)

    def test_a_failed_npm_update_is_reported_not_fatal(self):
        prefix = self.npm_prefix("node24")
        npm = executable(self.tmp / "tools" / "npm",
                         f'[ "$1" = prefix ] && echo "{prefix}" && exit 0\n'
                         f'[ "$1" = root ] && echo "{prefix}/lib/node_modules" && exit 0\nexit 1\n').parent
        out, _ = self.run_step(npm, prefix / "bin")
        self.assertIn("WARN sf CLI update failed", out)


if __name__ == "__main__":
    unittest.main()
