#!/usr/bin/env python3
"""update-toolchain.sh step 5 keeps CumulusCI's pipx venv upgradable on pipx 1.21+.

pipx 1.21 pins every injection it has recorded while it upgrades or reinstalls a venv, and
refuses an inject that breaks the main package's requirements. CumulusCI 4.11.0 declares
selenium<4 and SeleniumLibrary<6, so once the repo's Robot pins were recorded as injections
(how older pipx and this script installed them), every upgrade, reinstall and inject failed.
The step now uninjects the repo's recorded names first (setuptools and robot/requirements.txt),
installs them with the venv's own pip (`pipx runpip`), which records nothing, and passes
--assume-no-preinstalls to a reinstall only when pipx offers it, then upgrades (a reinstall keeps a
pinned spec such as cumulusci==4.10.1).

This runs the script's own step-5 block, from `CCI_VENV=` up to step 6's header, under bash with
`set -euo pipefail`, against a stub pipx that records its calls. No real pipx, pip or network.
Stdlib only.

Run with: python tests/toolchain/test_update_toolchain_cci.py
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "bash" / "update-toolchain.sh"
# /bin/bash first: on macOS it is bash 3.2, where an empty array under `set -u` is an error.
BASH = shutil.which("bash", path="/bin:/usr/bin") or "bash"
PY_TARGET = "3.13.99"


def step5():
    """The script's step-5 block after the pipx refresh: from `CCI_VENV=` to step 6's header."""
    text = SCRIPT.read_text(encoding="utf-8")
    m = re.search(r"^CCI_VENV=.*?(?=^# ── 6\.)", text, re.M | re.S)
    if not m:
        raise AssertionError("step 5's `CCI_VENV=` not found before `# ── 6.` in update-toolchain.sh")
    return m.group(0)


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class UpdateToolchainCci(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.calls = self.tmp / "calls.log"
        self.calls.touch()
        self.venvs = self.tmp / "venvs"
        self.venv = self.venvs / "cumulusci"
        self.python_alive()

    def python_alive(self):
        """The venv's python answers cci_python()'s version probe with the target patch."""
        executable(self.venv / "bin" / "python", f'echo "{PY_TARGET}"\n')

    def python_without_ssl(self):
        """The venv's python runs (`-c pass`) but fails cci_python()'s `import ssl` probe."""
        (self.venv / "bin" / "python").unlink()
        executable(self.venv / "bin" / "python", '[ "$2" = pass ] && exit 0\nexit 1\n')

    def python_wont_start(self):
        """The venv's python is there but fails to start, as with a bad mode or a missing library."""
        (self.venv / "bin" / "python").unlink()
        executable(self.venv / "bin" / "python", "exit 1\n")

    def python_gone(self):
        """The venv's python is a dangling symlink, as after its pyenv patch was uninstalled."""
        (self.venv / "bin" / "python").unlink()
        (self.venv / "bin" / "python").symlink_to(self.tmp / "uninstalled" / "python3")

    def record(self, injected, *, main_spec="cumulusci", pip_args=()):
        (self.venv / "pipx_metadata.json").write_text(
            json.dumps({"main_package": {"package_or_url": main_spec, "pip_args": list(pip_args)},
                        "injected_packages": {name: {} for name in injected}}))

    def pipx(self, *, assume_flag=True, fail=()):
        """A stub pipx. It logs each call except `--help` and `environment`, prints
        `--assume-no-preinstalls` in `reinstall --help` when assume_flag, and exits 1 for a
        subcommand named in fail. Like pipx, `uninstall` removes the venv, and `install` and
        `reinstall` leave one whose python runs."""
        help_text = "usage: pipx reinstall [--assume-no-preinstalls] ENV" if assume_flag else \
            "usage: pipx reinstall [--python PYTHON] ENV"
        failing = " ".join(fail)
        return executable(self.tmp / "tools" / "pipx", f'''
[ "$1" = environment ] && echo "{self.venvs}" && exit 0
[ "$1" = reinstall ] && [ "$2" = --help ] && echo "{help_text}" && exit 0
[ "$1" = runpip ] && [ "$3" = list ] && {{ echo "$*" >> "{self.tmp}/list.args"; [ "$4" = --uptodate ] && [ "$5" = --format=json ] || exit 1; cat "{self.tmp}/uptodate.json" 2>/dev/null; exit $?; }}
echo "pipx $*" >> "{self.calls}"
for f in {failing}; do [ "$1" = "$f" ] && exit 1; done
[ "$1" = runpip ] && [ "$3" = install ] && {{ cat "{self.tmp}/install.out" 2>/dev/null; [ -f "{self.tmp}/install.err" ] && cat "{self.tmp}/install.err" >&2; [ -f "{self.tmp}/install.rc" ] && exit "$(cat "{self.tmp}/install.rc")"; }}
[ "$1" = uninstall ] && rm -rf "{self.venv}"
{{ [ "$1" = install ] || [ "$1" = reinstall ]; }} && mkdir -p "{self.venv}/bin" && rm -f "{self.venv}/bin/python" && printf '#!/bin/sh\necho {PY_TARGET}\n' > "{self.venv}/bin/python" \
  && chmod +x "{self.venv}/bin/python"
exit 0
''')

    def run_step(self, pipx, *, py_upgraded=0, expect_exit=0, home=None, path_prefix=""):
        prelude = (
            "set -euo pipefail\n"
            f'REPO_ROOT="{REPO}"\nPY_TARGET_BIN="{sys.executable}"\nPY_TARGET={PY_TARGET}\n'
            f"PY_UPGRADED={py_upgraded}\nSTEP_FAILED=()\n"
            'log() { printf "LOG %s\\n" "$*"; }\nwarn() { printf "WARN %s\\n" "$*"; }\n'
            'die() { printf "DIE %s\\n" "$*"; exit 1; }\n'
            'fail_later() { warn "$*"; STEP_FAILED+=("$*"); }\n'
            'notice_later() { printf "NOTICE %s\\n" "$*"; }\n'
            f'PIPX=( "{pipx}" )\n'
        )
        env = {"PATH": path_prefix + "/usr/bin:/bin", "HOME": str(home or self.tmp)}
        proc = subprocess.run([BASH, "-c", prelude + step5() + '\necho "FAILED=${#STEP_FAILED[@]}"'],
                              env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, expect_exit, proc.stdout + proc.stderr)
        return proc.stdout, self.calls.read_text().splitlines()

    def test_recorded_repo_injections_are_uninjected_before_the_upgrade(self):
        # Names as an older pipx recorded them, in another spelling than robot/requirements.txt.
        self.record(["selenium", "Robotframework_SeleniumLibrary", "webdriver.manager",
                     "setuptools", "playwright"])
        out, calls = self.run_step(self.pipx())
        self.assertEqual(calls[0], "pipx uninject cumulusci Robotframework_SeleniumLibrary selenium setuptools webdriver.manager",
                         "setuptools and the robot/requirements.txt names, never the owner's own")
        self.assertEqual(calls[1], "pipx upgrade cumulusci")
        self.assertIn("FAILED=0", out)

    def test_recorded_repo_injections_are_uninjected_before_a_reinstall(self):
        self.record(["selenium", "setuptools"])
        _, calls = self.run_step(self.pipx(), py_upgraded=1)
        self.assertEqual(calls[:2], ["pipx uninject cumulusci selenium setuptools",
                                     f"pipx reinstall --assume-no-preinstalls cumulusci --python {sys.executable}"])

    def test_a_reinstall_is_followed_by_an_upgrade_then_the_repos_packages(self):
        # A reinstall keeps a pinned spec (cumulusci==4.10.1); the upgrade moves it, as on every other run.
        self.record([])
        out, calls = self.run_step(self.pipx(), py_upgraded=1)
        self.assertEqual(calls, [f"pipx reinstall --assume-no-preinstalls cumulusci --python {sys.executable}",
                                 "pipx upgrade cumulusci",
                                 f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt"])
        self.assertIn("FAILED=0", out)

    def test_a_failed_upgrade_after_a_reinstall_is_reported_not_fatal(self):
        self.record([])
        out, calls = self.run_step(self.pipx(fail=("upgrade",)), py_upgraded=1)
        self.assertEqual(calls[-1], f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt")
        self.assertIn("WARN pipx couldn't upgrade CCI after reinstalling it", out)
        self.assertIn("FAILED=1", out)

    def test_a_pyyaml_injection_from_the_old_gate_hints_is_the_repos(self):
        self.record(["PyYAML", "playwright"])
        _, calls = self.run_step(self.pipx())
        self.assertEqual(calls[0], "pipx uninject cumulusci PyYAML")
        self.calls.write_text("")
        self.record(["PyYAML"])
        self.python_gone()
        out, _ = self.run_step(self.pipx())
        self.assertNotIn("NOTICE", out)

    def test_a_venv_whose_python_is_gone_is_installed_afresh_and_its_own_injections_named(self):
        # Neither uninject (it runs the venv's Python) nor reinstall (it replays the recorded
        # Robot pins) works here, so the venv is removed and the install branch takes over.
        self.record(["selenium", "setuptools", "playwright", "rich-click"])
        self.python_gone()
        out, calls = self.run_step(self.pipx())
        self.assertEqual(calls[:2], ["pipx uninstall cumulusci",
                                     f"pipx install cumulusci --python {sys.executable}"])
        self.assertFalse([c for c in calls if c.startswith(("pipx uninject", "pipx reinstall", "pipx upgrade"))], calls)
        self.assertEqual(calls[-1], f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt", "the fresh install gets the repo's packages")
        self.assertIn("FAILED=0", out)
        notice = next(ln for ln in out.splitlines() if ln.startswith("NOTICE CCI was installed afresh"))
        copies = list(self.tmp.glob("pipx-backup-cumulusci-metadata-*.json"))
        self.assertEqual(len(copies), 1, "the record is copied to HOME before the uninstall deletes it")
        self.assertEqual(set(json.loads(copies[0].read_text())["injected_packages"]),
                         {"selenium", "setuptools", "playwright", "rich-click"})
        self.assertEqual(copies[0].stat().st_mode & 0o077, 0, "private: pip arguments can hold credentials")
        self.assertIn(str(copies[0]), notice)
        self.assertIn("playwright rich-click", notice)
        self.assertNotIn("setuptools", notice.split("injected into it:")[1].split(".")[0],
                         "setuptools is the repo's, put back by this step")
        self.assertIn("pipx runpip cumulusci install", notice)

    def test_a_venv_whose_python_runs_without_ssl_keeps_its_injections(self):
        # Uninject needs only a running interpreter; the reinstall then repairs the venv.
        self.record(["selenium", "playwright"])
        self.python_without_ssl()
        out, calls = self.run_step(self.pipx())
        self.assertEqual(calls[:2], ["pipx uninject cumulusci selenium",
                                     f"pipx reinstall --assume-no-preinstalls cumulusci --python {sys.executable}"])
        self.assertFalse([c for c in calls if c.startswith("pipx uninstall")], calls)
        self.assertNotIn("NOTICE", out)

    def test_a_dead_venv_says_how_to_link_back_commands_runpip_leaves_off_path(self):
        self.record(["selenium", "playwright"])
        self.python_gone()
        out, _ = self.run_step(self.pipx())
        notice = next(ln for ln in out.splitlines() if ln.startswith("NOTICE CCI was installed afresh"))
        self.assertIn("runpip doesn't put their commands on your PATH", notice)
        self.assertIn(f'ln -s "{self.venv}/bin/<command>" "$(pipx environment --value PIPX_BIN_DIR)/"', notice)
        self.assertNotIn("installed from a source other than PyPI", out)

    def test_a_dead_venv_installed_from_another_source_stops_without_the_spec(self):
        # A fresh install would replace a fork or a private index's build with PyPI's, so the
        # step stops and leaves the venv. Real specs and pip arguments can carry credentials
        # (a token in a git URL, a user:password index): assert no part of them shows.
        index = "https://example.invalid/simple"
        for spec, args in (("cumulusci @ git+https://example.invalid/fork.git", ()),
                           ("cumulusci", ("--index-url", index))):
            with self.subTest(spec=spec, args=args):
                self.calls.write_text("")
                self.record(["selenium"], main_spec=spec, pip_args=args)
                self.python_gone()
                out, calls = self.run_step(self.pipx(), expect_exit=1)
                self.assertIn("DIE CCI's venv Python is gone, and CCI was installed from a source other than PyPI", out)
                self.assertNotIn("example.invalid", out, "spec and pip arguments can hold credentials")
                self.assertEqual(calls, [], "nothing may be uninstalled or installed")
                self.assertTrue((self.venv / "pipx_metadata.json").exists(), "the record stays with the venv")
                self.assertEqual(list(self.tmp.glob("pipx-backup-cumulusci-metadata-*.json")), [])

    def test_a_pinned_pypi_spec_is_not_another_source(self):
        self.record(["selenium"], main_spec="cumulusci==4.10.1")
        self.python_gone()
        out, _ = self.run_step(self.pipx())
        self.assertNotIn("installed from a source other than PyPI", out)

    def test_a_dead_venv_with_only_the_repos_injections_gives_no_notice(self):
        self.record(["selenium", "setuptools"])
        self.python_gone()
        out, calls = self.run_step(self.pipx())
        self.assertEqual(calls[0], "pipx uninstall cumulusci")
        self.assertEqual(calls[-1], f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt")
        self.assertIn("FAILED=0", out)
        self.assertNotIn("NOTICE", out)
        self.assertEqual(len(list(self.tmp.glob("pipx-backup-cumulusci-metadata-*.json"))), 1,
                         "copied even then: the record also holds CCI's own install spec")

    def test_a_failed_copy_of_the_record_stops_before_the_uninstall(self):
        self.record(["selenium", "playwright"])
        self.python_gone()
        # A HOME that is a file, not a directory: the copy fails even as root, which
        # ignores a read-only directory's mode.
        home = self.tmp / "home-is-a-file"
        home.write_text("")
        out, calls = self.run_step(self.pipx(), expect_exit=1, home=home)
        self.assertEqual(calls, [], "no uninstall without a copy of the record")
        self.assertTrue((self.venv / "pipx_metadata.json").exists())
        self.assertIn("DIE couldn't copy pipx's record of CCI", out)

    def test_a_python_that_is_there_but_wont_start_stops_without_removing_the_venv(self):
        self.record(["selenium", "playwright"])
        self.python_wont_start()
        out, calls = self.run_step(self.pipx(), expect_exit=1)
        self.assertEqual(calls, [], "no uninject, uninstall or reinstall")
        self.assertTrue((self.venv / "pipx_metadata.json").exists())
        self.assertIn("is there but won't start", out)
        self.assertIn("pipx can't upgrade, reinstall or inject into CumulusCI", out)

    def test_a_failed_uninstall_of_a_dead_venv_stops_with_the_guide(self):
        self.record(["selenium"])
        self.python_gone()
        out, calls = self.run_step(self.pipx(fail=("uninstall",)), expect_exit=1)
        self.assertEqual(calls, ["pipx uninstall cumulusci"])
        self.assertIn("DIE couldn't remove CCI's broken venv", out)
        self.assertIn("pipx can't upgrade, reinstall or inject into CumulusCI", out)

    def test_a_failed_reinstall_stops_with_the_guide_and_how_to_restore_the_repos_packages(self):
        self.record(["selenium"])
        out, calls = self.run_step(self.pipx(fail=("reinstall",)), py_upgraded=1, expect_exit=1)
        self.assertEqual(calls[0], "pipx uninject cumulusci selenium")
        self.assertIn("DIE pipx couldn't reinstall CCI", out)
        self.assertIn("pipx can't upgrade, reinstall or inject into CumulusCI", out)
        self.assertIn(f'pipx runpip cumulusci install "setuptools>=75.4" -r "{REPO}/robot/requirements.txt"', out,
                      "an absolute path, so the printed command works from any directory")

    def test_no_venv_is_installed_afresh_without_touching_a_record(self):
        shutil.rmtree(self.venv)
        out, calls = self.run_step(self.pipx())
        self.assertEqual(calls, [f"pipx install cumulusci --python {sys.executable}",
                                 f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt"])
        self.assertIn("FAILED=0", out)

    def test_a_failed_fresh_install_stops_with_the_install_guide(self):
        # The one path that leaves CCI uninstalled: say so loudly, and install nothing after it.
        self.record(["selenium"])
        self.python_gone()
        out, calls = self.run_step(self.pipx(fail=("install",)), expect_exit=1)
        self.assertEqual(calls, ["pipx uninstall cumulusci",
                                 f"pipx install cumulusci --python {sys.executable}"])
        self.assertIn("DIE pipx couldn't install CCI", out)
        self.assertIn("local-installation.md", out)

    def test_a_venv_whose_python_is_gone_with_no_repo_record_is_reinstalled(self):
        self.record(["playwright"])
        self.python_gone()
        _, calls = self.run_step(self.pipx())
        self.assertEqual(calls[0], f"pipx reinstall --assume-no-preinstalls cumulusci --python {sys.executable}")

    def test_nothing_is_uninjected_when_only_the_owners_packages_are_recorded(self):
        self.record(["playwright", "rich-click"])
        _, calls = self.run_step(self.pipx())
        self.assertFalse([c for c in calls if c.startswith("pipx uninject")], calls)

    def test_a_missing_or_unreadable_record_uninjects_nothing(self):
        _, calls = self.run_step(self.pipx())  # no pipx_metadata.json
        self.assertFalse([c for c in calls if c.startswith("pipx uninject")], calls)
        (self.venv / "pipx_metadata.json").write_text("{not json")
        self.calls.write_text("")
        _, calls = self.run_step(self.pipx())
        self.assertFalse([c for c in calls if c.startswith("pipx uninject")], calls)

    def test_the_repos_packages_go_in_through_the_venvs_pip_and_nothing_is_injected(self):
        self.record([])
        _, calls = self.run_step(self.pipx())
        self.assertEqual(calls[-1], f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt")
        self.assertFalse([c for c in calls if c.startswith("pipx inject")], calls)

    def test_a_failed_robot_install_is_reported_not_fatal(self):
        self.record([])
        out, _ = self.run_step(self.pipx(fail=("runpip",)))
        self.assertIn("WARN couldn't install the repo's packages into CCI's venv", out)
        self.assertIn("FAILED=1", out)

    def test_a_reinstall_assumes_no_preinstalls_when_pipx_offers_the_flag(self):
        self.record([])
        _, calls = self.run_step(self.pipx(assume_flag=True), py_upgraded=1)
        self.assertIn(f"pipx reinstall --assume-no-preinstalls cumulusci --python {sys.executable}", calls)

    def test_a_reinstall_omits_the_flag_on_a_pipx_without_it(self):
        self.record([])
        _, calls = self.run_step(self.pipx(assume_flag=False), py_upgraded=1)
        self.assertIn(f"pipx reinstall cumulusci --python {sys.executable}", calls)

    PIP_CONFLICT = (
        "Installing collected packages: selenium\n\n"
        "ERROR: pip's dependency resolver does not currently take into account all the packages "
        "that are installed. This behaviour is the source of the following dependency conflicts.\n"
        "cumulusci 4.11.0 requires robotframework-seleniumlibrary<6, but you have "
        "robotframework-seleniumlibrary 6.9.0 which is incompatible.\n"
        "cumulusci 4.11.0 requires selenium<4, but you have selenium 4.55.0 which is incompatible.\n"
        "Successfully installed selenium-4.55.0\n")

    def test_a_current_cci_is_not_upgraded_so_the_robot_packages_stay_put(self):
        # `pipx upgrade` re-resolves CCI's pins and downgrades selenium even as a no-op.
        self.record([])
        (self.tmp / "uptodate.json").write_text('[{"name": "pip", "version": "1"}, {"name": "CumulusCI", "version": "4.11.0"}]\n')
        (self.tmp / "install.out").write_text("Requirement already satisfied: setuptools>=75.4 in venv\n")
        out, calls = self.run_step(self.pipx())
        self.assertEqual(calls, [f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt"])
        self.assertIn("skipping pipx upgrade", out)
        self.assertNotIn("ERROR", out)
        self.assertIn("FAILED=0", out)

    def test_a_current_cci_is_still_upgraded_after_an_uninject_this_run(self):
        # Pipx older than 1.21 removes PyYAML with the uninject; only the upgrade restores it.
        self.record(["PyYAML"])
        (self.tmp / "uptodate.json").write_text('[{"name": "CumulusCI", "version": "4.11.0"}]\n')
        _, calls = self.run_step(self.pipx())
        self.assertTrue(calls[0].startswith("pipx uninject cumulusci"), calls)
        self.assertEqual(calls[1], "pipx upgrade cumulusci")

    def test_the_currency_check_asks_pip_for_the_uptodate_json_list(self):
        # The stub refuses any other list form, so a changed flag turns the skip into an upgrade.
        self.record([])
        (self.tmp / "uptodate.json").write_text('[{"name": "CumulusCI", "version": "4.11.0"}]\n')
        self.run_step(self.pipx())
        self.assertEqual((self.tmp / "list.args").read_text().strip(),
                         "runpip cumulusci list --uptodate --format=json")

    def test_a_current_cci_from_another_source_is_still_upgraded(self):
        # pip compares versions only: a Git branch at the latest release's version reads as
        # current while the branch has newer commits, and pip arguments can name another index.
        for spec, pip_args in (("git+https://github.com/example/CumulusCI@main", ()),
                               ("cumulusci", ("--index-url", "https://mirror.example/simple"))):
            with self.subTest(spec=spec, pip_args=pip_args):
                self.calls.write_text("")
                self.record([], main_spec=spec, pip_args=pip_args)
                (self.tmp / "uptodate.json").write_text('[{"name": "CumulusCI", "version": "4.11.0"}]\n')
                out, calls = self.run_step(self.pipx())
                self.assertEqual(calls[0], "pipx upgrade cumulusci")
                self.assertNotIn("skipping pipx upgrade", out)

    def test_a_current_cci_with_no_readable_record_is_still_upgraded(self):
        (self.tmp / "uptodate.json").write_text('[{"name": "CumulusCI", "version": "4.11.0"}]\n')
        for record in (None, "{not json", '{"injected_packages": {}}'):
            with self.subTest(record=record):
                self.calls.write_text("")
                meta = self.venv / "pipx_metadata.json"
                if record is None:
                    meta.unlink(missing_ok=True)
                else:
                    meta.write_text(record)
                _, calls = self.run_step(self.pipx())
                self.assertEqual(calls[0], "pipx upgrade cumulusci")

    def test_a_current_cci_pinned_on_pypi_is_not_upgraded(self):
        self.record([], main_spec="cumulusci==4.11.0")
        (self.tmp / "uptodate.json").write_text('[{"name": "CumulusCI", "version": "4.11.0"}]\n')
        out, calls = self.run_step(self.pipx())
        self.assertNotIn("pipx upgrade cumulusci", calls)
        self.assertIn("skipping pipx upgrade", out)

    def test_an_outdated_cci_is_upgraded(self):
        self.record([])
        (self.tmp / "uptodate.json").write_text('[{"name": "pip", "version": "1"}]\n')
        _, calls = self.run_step(self.pipx())
        self.assertEqual(calls[0], "pipx upgrade cumulusci")

    def test_an_empty_uptodate_list_upgrades_not_skips(self):
        # pip exits 0 with [] when the index is unreachable: that must not read as current.
        self.record([])
        (self.tmp / "uptodate.json").write_text("[]\n")
        _, calls = self.run_step(self.pipx())
        self.assertEqual(calls[0], "pipx upgrade cumulusci")

    def test_an_unreadable_outdated_list_upgrades_as_before(self):
        self.record([])
        (self.tmp / "uptodate.json").write_text("not json\n")
        _, calls = self.run_step(self.pipx())
        self.assertEqual(calls[0], "pipx upgrade cumulusci")

    def test_pips_expected_conflict_error_becomes_one_note(self):
        self.record([])
        (self.tmp / "install.out").write_text(self.PIP_CONFLICT)
        out, _ = self.run_step(self.pipx())
        self.assertNotIn("ERROR", out)
        self.assertNotIn("cumulusci 4.11.0 requires", out)
        self.assertEqual(out.count("(expected: CCI declares selenium<4"), 1)
        self.assertIn("Successfully installed selenium-4.55.0", out)

    def test_pips_conflict_error_on_stderr_also_becomes_the_note(self):
        # pip writes the resolver ERROR to stderr: the filter must read stderr too.
        self.record([])
        (self.tmp / "install.err").write_text(self.PIP_CONFLICT)
        out, _ = self.run_step(self.pipx())
        self.assertNotIn("ERROR", out)
        self.assertEqual(out.count("(expected: CCI declares selenium<4"), 1)

    def test_an_unexpected_conflict_line_keeps_the_whole_original_block(self):
        self.record([])
        (self.tmp / "install.out").write_text(self.PIP_CONFLICT.replace(
            "Successfully", "foo 1.0 requires bar<2, but you have bar 3 which is incompatible.\nSuccessfully"))
        out, _ = self.run_step(self.pipx())
        self.assertIn("ERROR: pip's dependency resolver", out)
        self.assertIn("foo 1.0 requires bar<2", out)
        self.assertIn("cumulusci 4.11.0 requires selenium<4", out)
        self.assertNotIn("(expected:", out)

    def test_a_not_installed_conflict_line_keeps_the_original_block(self):
        self.record([])
        for extra_first in (False, True):
            lines = self.PIP_CONFLICT.splitlines(True)
            extra = "foo 1.0 requires bar, which is not installed.\n"
            lines.insert(3 if extra_first else 4, extra)
            (self.tmp / "install.out").write_text("".join(lines))
            out, _ = self.run_step(self.pipx())
            self.assertIn("ERROR: pip's dependency resolver", out)
            self.assertIn("foo 1.0 requires bar, which is not installed.", out)
            self.assertIn("cumulusci 4.11.0 requires selenium<4", out)
            self.assertNotIn("(expected:", out)

    def test_a_header_with_no_conflict_lines_is_not_the_note(self):
        self.record([])
        (self.tmp / "install.out").write_text(
            "ERROR: pip's dependency resolver does not currently take into account all the packages "
            "that are installed.\nSuccessfully installed selenium-4.55.0\n")
        out, _ = self.run_step(self.pipx())
        self.assertIn("ERROR: pip's dependency resolver", out)
        self.assertNotIn("(expected:", out)

    def test_a_conflict_block_at_the_end_of_the_output_is_still_printed(self):
        # No trailing line follows the block: only the end-of-input flush prints it.
        self.record([])
        (self.tmp / "install.out").write_text(
            "ERROR: pip's dependency resolver does not currently take into account all the packages "
            "that are installed.\nfoo 1.0 requires bar<2, but you have bar 3.0 which is incompatible.\n")
        out, _ = self.run_step(self.pipx())
        self.assertIn("ERROR: pip's dependency resolver", out)
        self.assertIn("foo 1.0 requires bar<2", out)

    def test_a_single_expected_pin_still_becomes_the_note(self):
        self.record([])
        (self.tmp / "install.out").write_text(
            "ERROR: pip's dependency resolver does not currently take into account all the packages "
            "that are installed.\ncumulusci 4.11.0 requires selenium<4, but you have selenium 4.55.0 "
            "which is incompatible.\nSuccessfully installed selenium-4.55.0\n")
        out, _ = self.run_step(self.pipx())
        self.assertNotIn("ERROR", out)
        self.assertEqual(out.count("(expected:"), 1)

    def test_a_changed_pin_bound_keeps_the_original_block(self):
        self.record([])
        (self.tmp / "install.out").write_text(self.PIP_CONFLICT.replace("selenium<4", "selenium<5"))
        out, _ = self.run_step(self.pipx())
        self.assertIn("ERROR: pip's dependency resolver", out)
        self.assertIn("requires selenium<5", out)
        self.assertNotIn("(expected:", out)

    def test_blank_lines_between_expected_pins_still_become_one_note(self):
        self.record([])
        (self.tmp / "install.out").write_text(self.PIP_CONFLICT.replace(
            "cumulusci 4.11.0 requires selenium<4", "\ncumulusci 4.11.0 requires selenium<4"))
        out, _ = self.run_step(self.pipx())
        self.assertNotIn("ERROR", out)
        self.assertEqual(out.count("(expected:"), 1)

    def test_blank_lines_before_an_unexpected_line_keep_the_original_block(self):
        self.record([])
        (self.tmp / "install.out").write_text(self.PIP_CONFLICT.replace(
            "Successfully", "\nfoo 1.0 requires bar, which is not installed.\nSuccessfully"))
        out, _ = self.run_step(self.pipx())
        self.assertIn("ERROR: pip's dependency resolver", out)
        self.assertIn("foo 1.0 requires bar", out)

    def test_a_pip_failure_after_the_error_block_is_still_a_failure(self):
        self.record([])
        (self.tmp / "install.out").write_text(self.PIP_CONFLICT)
        (self.tmp / "install.rc").write_text("1")
        out, _ = self.run_step(self.pipx())
        self.assertIn("FAILED=1", out)
        self.assertIn("WARN couldn't install the repo's packages", out)

    def test_a_failing_output_filter_is_reported(self):
        self.record([])
        fake = self.tmp / "fakebin"
        executable(fake / "awk", "cat >/dev/null\nexit 3\n")
        out, _ = self.run_step(self.pipx(), path_prefix=f"{fake}:")
        self.assertIn("FAILED=1", out)
        self.assertIn("output filter for pip's install exited 3", out)

    def test_another_pip_error_still_shows(self):
        self.record([])
        (self.tmp / "install.out").write_text("ERROR: Could not find a version that satisfies the requirement x\n")
        out, _ = self.run_step(self.pipx())
        self.assertIn("ERROR: Could not find a version", out)

    def test_a_failed_upgrade_falls_back_to_a_reinstall(self):
        self.record([])
        out, calls = self.run_step(self.pipx(fail=("upgrade",)))
        self.assertEqual(calls, ["pipx upgrade cumulusci",
                                 f"pipx reinstall --assume-no-preinstalls cumulusci --python {sys.executable}",
                                 f"pipx runpip cumulusci install setuptools>=75.4 -r {REPO}/robot/requirements.txt"],
                         "the upgrade already failed: no second one after the fallback reinstall")
        self.assertIn("WARN pipx upgrade failed", out)

    def test_a_failed_uninject_stops_before_pipx_touches_the_venv(self):
        self.record(["selenium"])
        out, calls = self.run_step(self.pipx(fail=("uninject",)), expect_exit=1)
        self.assertEqual(calls, ["pipx uninject cumulusci selenium"])
        self.assertIn("DIE couldn't uninject the repo's packages", out)
        self.assertIn(f'pipx runpip cumulusci install "setuptools>=75.4" -r "{REPO}/robot/requirements.txt"', out)
        self.assertIn("pipx can't upgrade, reinstall or inject into CumulusCI", out)


if __name__ == "__main__":
    unittest.main()
