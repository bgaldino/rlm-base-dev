#!/usr/bin/env python3
"""validate_setup's sf CLI check: it names the sf that runs, passes the supported two-install setup
(nvm's npm sf first, one standalone or Homebrew sf of the same version after it, for shells outside
the repo), and WARNs on any other shadowed copy.

Fake `sf` executables on a temporary PATH; no real sf, no org. Stdlib only.

Run with: python tests/toolchain/test_validate_setup_sf.py
"""
import logging
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from tasks.rlm_validate_setup import FAIL, PASS, WARN, ValidateSetup  # noqa: E402


class ValidateSetupSf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        saved = os.environ.get("PATH", "")
        self.addCleanup(os.environ.__setitem__, "PATH", saved)
        self.task = object.__new__(ValidateSetup)
        self.task.logger = logging.getLogger("validate_setup_sf_test")

    def fake_sf(self, subdir, version):
        """An executable `sf` under tmp/<subdir> that prints a CLI version line."""
        d = Path(self.tmp.name) / subdir
        d.mkdir(parents=True, exist_ok=True)
        sf = d / "sf"
        sf.write_text(f"#!/bin/sh\necho '@salesforce/cli/{version} darwin-arm64 node-v24.22.0'\n")
        sf.chmod(sf.stat().st_mode | stat.S_IXUSR)
        return d

    def on_path(self, *dirs):
        # Only the fake dirs: the Docker image (and a distro npm) puts a real sf in /usr/bin, which
        # would count as a second install. The fakes need nothing else: `#!/bin/sh` is absolute
        # and `echo` is a builtin.
        os.environ["PATH"] = os.pathsep.join(str(d) for d in dirs)

    def test_one_install_passes_and_names_its_path(self):
        first = self.fake_sf("a/node_modules/@salesforce/cli/bin", "2.154.4")
        self.on_path(first)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], PASS, result)
        self.assertIn(str(first / "sf"), result["detail"])
        self.assertIn("(npm)", result["detail"])

    def test_a_standalone_of_the_same_version_after_npm_passes_and_is_named(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("standalone/sf/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], PASS, result)
        self.assertIn(str(first / "sf"), result["detail"])
        self.assertIn(str(second / "sf"), result["detail"], "the other copy is still named")
        self.assertIn("outside the repo", result["detail"])

    def test_a_homebrew_sf_of_the_same_version_after_npm_passes(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("homebrew/Cellar/sf/2.154.4/bin", "2.154.4")
        self.on_path(first, second)
        self.assertEqual(self.task._check_sf_cli()["status"], PASS)

    def test_a_standalone_of_another_version_after_npm_warns_and_names_both(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("standalone/sf/bin", "2.150.6")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn(str(first / "sf"), result["detail"])
        self.assertIn(str(second / "sf"), result["detail"])
        self.assertIn("2.150.6", result["detail"], "the shadowed copy's own version is reported")
        self.assertIn("standalone installer", result["detail"])
        self.assertIn("standalone installer one is older", result["detail"])
        self.assertIn(f"`{second / 'sf'} update`", result["detail"], "names the stale copy by full path")

    def test_a_path_with_a_space_is_quoted_in_the_update_command(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("my tools/sf/bin", "2.150.6")
        self.on_path(first, second)
        detail = self.task._check_sf_cli()["detail"]
        self.assertIn(f"`'{second / 'sf'}' update`", detail, "pasteable as one argument")

    def test_a_second_npm_copy_warns_even_at_the_same_version(self):
        first = self.fake_sf("node26/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("node24/node_modules/@salesforce/cli/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN)
        self.assertIn("another sf is later on PATH", result["detail"])

    def test_an_npm_copy_under_homebrews_node_is_a_second_npm_copy(self):
        first = self.fake_sf("nvm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("homebrew/lib/node_modules/@salesforce/cli/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("2.154.4, npm)", result["detail"], "classified npm, not Homebrew")
        self.assertNotIn("different version", result["detail"])

    def test_a_homebrew_sf_of_another_version_names_brew_upgrade_when_it_is_older(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("homebrew/Cellar/sf/2.150.0/bin", "2.150.0")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("brew upgrade sf", result["detail"])
        self.assertIn("Homebrew one is older", result["detail"])
        self.assertIn("bottle that trails npm's latest", result["detail"], "a lagging bottle isn't fixable")
        self.assertIn("pinned formula", result["detail"])

    def test_the_other_copy_being_newer_says_to_update_the_npm_one(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.150.0")
        second = self.fake_sf("standalone/sf/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("the one that runs is older", result["detail"])
        self.assertIn("npm install -g", result["detail"])
        self.assertNotIn(" update`", result["detail"])

    def test_versions_compare_as_numbers_not_strings(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.99.0")
        second = self.fake_sf("standalone/sf/bin", "2.100.0")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("the one that runs is older", result["detail"])

    def test_an_unclassified_install_running_first_is_said_so(self):
        first = self.fake_sf("wrapper/bin", "2.154.4")
        second = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("could not be told", result["detail"])

    def test_a_non_npm_sf_ahead_of_the_npm_one_warns(self):
        first = self.fake_sf("standalone/sf/bin", "2.154.4")
        second = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("may not be loaded", result["detail"])
        self.assertIn("login shell that started in the repo", result["detail"],
                      "`.envrc` can be loaded and still lose to the system paths")

    def test_a_homebrew_sf_ahead_of_the_npm_one_warns(self):
        # The usual shape of a login shell that started in the repo: brew shellenv put Homebrew first.
        first = self.fake_sf("homebrew/Cellar/sf/2.154.4/bin", "2.154.4")
        second = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("(Homebrew)", result["detail"])
        self.assertIn("login shell that started in the repo", result["detail"])

    def test_an_unreadable_other_version_is_not_called_a_different_version(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("standalone/sf/bin", "2.154.4")
        (second / "sf").write_text("#!/bin/sh\nexit 1\n")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("could not report its version", result["detail"])
        self.assertNotIn("different version", result["detail"])

    def test_a_matching_version_from_a_failed_probe_is_not_trusted(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("standalone/sf/bin", "2.154.4")
        (second / "sf").write_text(
            "#!/bin/sh\necho '@salesforce/cli/2.154.4 darwin-arm64 node-v24.22.0'\nexit 1\n")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN, result)
        self.assertIn("could not report its version", result["detail"])

    def test_two_other_installs_after_npm_warn(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("standalone/sf/bin", "2.154.4")
        third = self.fake_sf("homebrew/Cellar/sf/2.154.4/bin", "2.154.4")
        self.on_path(first, second, third)
        self.assertEqual(self.task._check_sf_cli()["status"], WARN)

    def test_an_unclassified_install_after_npm_warns(self):
        first = self.fake_sf("npm/node_modules/@salesforce/cli/bin", "2.154.4")
        second = self.fake_sf("elsewhere/bin", "2.154.4")
        self.on_path(first, second)
        result = self.task._check_sf_cli()
        self.assertEqual(result["status"], WARN)
        self.assertIn("could not be told", result["detail"])

    def test_the_same_install_reached_twice_is_not_a_second_install(self):
        real = self.fake_sf("real", "2.154.4")
        link_dir = Path(self.tmp.name) / "linked"
        link_dir.mkdir()
        (link_dir / "sf").symlink_to(real / "sf")
        self.on_path(link_dir, real)
        self.assertEqual(self.task._check_sf_cli()["status"], PASS)

    def test_an_old_major_still_fails(self):
        self.on_path(self.fake_sf("old", "1.99.0"))
        self.assertEqual(self.task._check_sf_cli()["status"], FAIL)

    def test_install_methods(self):
        m = ValidateSetup._sf_install_method
        self.assertEqual(m("/x/lib/node_modules/@salesforce/cli/bin/run.js"), "npm")
        self.assertEqual(m("/opt/homebrew/Cellar/sf/2.1/bin/sf"), "Homebrew")
        self.assertEqual(m("/home/u/.local/share/sf/client/2.1/bin/sf"), "standalone installer")
        self.assertEqual(m("/usr/local/bin/something"), "")
        # Homebrew's sf is an npm package: its path holds node_modules too, and is still Homebrew.
        self.assertEqual(
            m("/opt/homebrew/Cellar/sf/2.1/libexec/lib/node_modules/@salesforce/cli/bin/run.js"), "Homebrew")
        self.assertEqual(m("/usr/local/Cellar/sf/2.1/bin/sf"), "Homebrew", "the sf keg alone marks the formula")
        # Another formula's keg is not the sf formula: a Homebrew nvm's Node under Cellar/nvm is npm.
        self.assertEqual(m("/opt/homebrew/Cellar/nvm/0.40.3/versions/node/v26.1.0/lib/node_modules"
                           "/@salesforce/cli/bin/run.js"), "npm")
        # An npm global under Homebrew's Node (no Cellar) is a plain npm install.
        self.assertEqual(m("/opt/homebrew/lib/node_modules/@salesforce/cli/bin/run.js"), "npm")


if __name__ == "__main__":
    unittest.main()
