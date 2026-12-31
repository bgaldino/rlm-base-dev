"""
CumulusCI task to validate the local developer setup for rlm-base-dev.

Checks Python, CumulusCI, Salesforce CLI, SFDMU plugin version, Node.js,
and Robot Framework dependencies (Robot, selenium, SeleniumLibrary,
webdriver-manager, Chrome/Chromium, ChromeDriver, urllib3). Honours the
Robot helpers' browser overrides (CHROME_BINARY / CHROME_BIN and
CHROMEDRIVER_PATH) and flags a Chrome/ChromeDriver major-version mismatch. Optionally
auto-fixes an outdated or missing SFDMU plugin (auto_fix), robot
dependencies via pipx runpip (auto_fix_robot, on by default), and urllib3
via pipx runpip (auto_fix_urllib3, off by default). Not pipx inject: pipx
1.21+ refuses an inject that breaks CumulusCI's own requirements, and the
repo's selenium 4 and SeleniumLibrary 6 do. Warns when the gate
interpreter (scripts/ai/gate_python.py) is missing or can't run every
pr_gate.py check. Fails when Playwright for the browser setup scripts
(.venv-ui) is missing or does not work; auto_fix_ui creates it (off by default),
and require_ui=false turns that failure into a warning.

Run without an org:
    cci task run validate_setup

Options:
    auto_fix                Auto-update SFDMU if outdated (default: true)
    auto_fix_robot          Auto-install robot deps via pipx runpip if missing (default: true)
    auto_fix_urllib3        Auto-install/upgrade urllib3 if missing or outdated (default: false)
    auto_fix_ui             Create or repair .venv-ui, with Playwright and its browser (default: false)
    require_ui              Fail, not warn, when Playwright is missing or does not work (default: true)
    required_sfdmu_version  Minimum SFDMU version (default: 5.6.4)
    fail_on_error           Raise on required check failures (default: true)
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.setup_ui_utils import (
    BROKEN, PYTHON_VARIABLE, READY, check_setup_ui, how_to_set_up, install_setup_ui, is_borrowed,
    wrong_browser,
)
from tasks.soql_utils import option_flag
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from sf_errors import sf_error_detail  # noqa: E402

try:
    from cumulusci.core.exceptions import TaskOptionsError
    from cumulusci.core.tasks import BaseTask
except ImportError:
    BaseTask = object  # type: ignore[assignment,misc]
    TaskOptionsError = Exception  # type: ignore[assignment,misc]

# ── minimum required versions ────────────────────────────────────────────────
# 3.11: CumulusCI 4.10.1 (MIN_CCI) requires Python >=3.11,<3.14, so a 3.10
# interpreter cannot install the CumulusCI this project needs. (3.10 was the
# floor for the schema-diff / skill-manifest scripts' PEP 604 syntax.) The CI
# workflow pins 3.13, the dev-environment-setup default.
MIN_PYTHON: Tuple[int, ...] = (3, 11)
# 4.10.1 is the first CumulusCI that reads the org token when `sf` redacts it
# (sf 2.136.8+); older versions fail org commands with INVALID_AUTH_HEADER.
# Matches minimum_cumulusci_version in cumulusci.yml.
MIN_CCI: Tuple[int, ...] = (4, 10, 1)
MIN_SF_MAJOR: int = 2
# 5.6.4 is the floor (not just 5.x): 5.6.4 fixed upsert matching for
# relationship externalIds (5.6.4 release, commit 50be987) — qb-prm/qb-prm-pricing upserts
# ChannelProgramMember on Partner.Name;Program.Name and duplicates it on every
# rerun with older plugins — and 5.6.3 fixed the #N/A/N/A null-token
# semantics the extraction post-processing relies on.
MIN_SFDMU_DEFAULT: str = "5.6.4"
MIN_URLLIB3: Tuple[int, ...] = (2, 6, 3)
MIN_URLLIB3_STR: str = "2.6.3"
MIN_SELENIUM: Tuple[int, ...] = (4, 10)
MIN_SELENIUM_STR: str = "4.10"

# ── status tokens ────────────────────────────────────────────────────────────
PASS = "PASS"
WARN = "WARN"
FAIL = "FAIL"
FIXED = "FIXED"


def _parse_version(version_str: str) -> Tuple[int, ...]:
    """Parse '4.38.0' → (4, 38, 0). Non-numeric segments stop the parse."""
    parts: List[int] = []
    for segment in version_str.strip().lstrip("v").split("."):
        try:
            parts.append(int(segment))
        except ValueError:
            break
    return tuple(parts) if parts else (0,)


class ValidateSetup(BaseTask):
    """Validate the local developer setup for rlm-base-dev.

    Checks each required tool and version, logs a clear pass/warn/fail result
    for each, and prints a summary. When auto_fix=true the SFDMU plugin is
    automatically installed or updated if it is absent or below the required
    version. When auto_fix_robot=true (default), missing Robot Framework
    dependencies are automatically installed via ``pipx runpip cumulusci install
    -r robot/requirements.txt``. When auto_fix_urllib3=true, urllib3 may also be
    installed or upgraded via pipx runpip (default false). Chrome/Chromium is
    never auto-installed (requires a manual ``brew install --cask google-chrome``).
    """

    task_options: Dict[str, Dict[str, Any]] = {
        "auto_fix": {
            "description": (
                "Automatically install or update the SFDMU plugin when it is "
                "missing or below required_sfdmu_version. Default: true."
            ),
            "required": False,
        },
        "auto_fix_robot": {
            "description": (
                "When true, run pipx runpip cumulusci install -r robot/requirements.txt "
                "to install missing Robot Framework dependencies (robotframework, "
                "robotframework-seleniumlibrary, selenium, webdriver-manager, urllib3). "
                "Default: true — robot tasks are required and deps are auto-installed "
                "on first run."
            ),
            "required": False,
        },
        "auto_fix_urllib3": {
            "description": (
                "When true, run pipx runpip to install or upgrade urllib3 in the "
                "CumulusCI environment if it is missing or below the minimum "
                f"version ({MIN_URLLIB3_STR}). Independent of auto_fix (which "
                "only affects SFDMU). Default: false — urllib3 is optional and "
                "env changes are opt-in."
            ),
            "required": False,
        },
        "auto_fix_ui": {
            "description": (
                "When true, create or repair .venv-ui, the environment with Playwright "
                "and its browser that the browser setup tasks use. Default: false — "
                "the check then only says which command to run."
            ),
            "required": False,
        },
        "require_ui": {
            "description": (
                "When true, Playwright for the browser setup scripts (.venv-ui) that is "
                "missing or does not work is a failure that names the command to run. "
                "When false, it is a warning, and a failure only when auto_fix_ui could "
                "not set it up. A build passes false. Default: true."
            ),
            "required": False,
        },
        "required_sfdmu_version": {
            "description": (
                f"Minimum required SFDMU plugin version. Default: {MIN_SFDMU_DEFAULT}. "
                "SFDMU v5 is required — v4.x has been deprecated. The project's "
                "export.json files and CSV data are formatted for v5 compatibility."
            ),
            "required": False,
        },
        "fail_on_error": {
            "description": (
                "Raise a task exception when one or more required checks fail. "
                "Warnings (optional dependencies) never cause a failure. Default: true."
            ),
            "required": False,
        },
    }

    # ── entry point ───────────────────────────────────────────────────────────

    def _run_task(self) -> None:
        auto_fix = self._bool_option("auto_fix", default=True)
        auto_fix_robot = self._bool_option("auto_fix_robot", default=True)
        auto_fix_urllib3 = self._bool_option("auto_fix_urllib3", default=False)
        auto_fix_ui = self._bool_option("auto_fix_ui", default=False)
        require_ui = self._bool_option("require_ui", default=True)
        fail_on_error = self._bool_option("fail_on_error", default=True)
        required_sfdmu = self.options.get("required_sfdmu_version") or MIN_SFDMU_DEFAULT

        # Tracks whether _install_robot_deps() has already been attempted/succeeded.
        self._robot_deps_fixed: bool = False    # True → install succeeded
        self._robot_deps_attempted: bool = False  # True → install ran (success or failure)

        self.logger.info("=" * 60)
        self.logger.info("Validating developer setup for rlm-base-dev...")
        self.logger.info("=" * 60)

        results: List[Dict[str, str]] = [
            self._check_python(),
            self._check_cumulusci(),
            self._check_node(),
            self._check_sf_cli(),
            self._check_sfdmu(required_sfdmu, auto_fix),
            self._check_robot(auto_fix_robot),
            self._check_selenium(auto_fix_robot),
            self._check_selenium_library(auto_fix_robot),
            self._check_webdriver_manager(auto_fix_robot),
            self._check_chrome_chromium(),
            self._check_chromedriver(auto_fix_robot),
        ]
        version_match = self._check_chrome_driver_versions()
        if version_match:
            results.append(version_match)
        results.append(self._check_urllib3(auto_fix_urllib3))
        results.append(self._check_setup_ui(auto_fix_ui, require_ui))
        results.append(self._check_gate_python())

        self._log_summary(results)

        if fail_on_error:
            failures = [r for r in results if r["status"] == FAIL]
            if failures:
                labels = ", ".join(r["label"] for r in failures)
                raise TaskOptionsError(f"Setup validation failed for: {labels}")

    # ── individual checks ─────────────────────────────────────────────────────

    def _check_python(self) -> Dict[str, str]:
        label = "Python"
        current = sys.version_info[:3]
        ver_str = ".".join(str(x) for x in current)
        min_str = ".".join(str(x) for x in MIN_PYTHON)
        if current >= MIN_PYTHON:
            return self._ok(label, ver_str)
        return self._fail(label, f"{ver_str} — requires {min_str}+")

    def _check_gate_python(self) -> Dict[str, str]:
        """The interpreter that runs scripts/ai/pr_gate.py locally and in the agent Stop hook.

        WARN, not FAIL: org builds don't need it. Without it, though, the local gate reports
        MISSING-DEP and a loop builder can't finish, so say so here rather than mid-run.
        """
        label = "Gate interpreter"
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        scripts_ai = os.path.join(repo_root, "scripts", "ai")
        sys.path.insert(0, scripts_ai)
        try:
            import gate_python  # noqa: PLC0415
            from pathlib import Path  # noqa: PLC0415

            python, problems = gate_python.problems(Path(repo_root))
        except Exception as exc:
            return self._warn(label, f"check failed: {exc}")
        finally:
            if scripts_ai in sys.path:
                sys.path.remove(scripts_ai)
        if problems:
            return self._warn(
                label, "; ".join(problems) + " — create it as described in scripts/ai/gate_python.py"
            )
        return self._ok(label, str(python))

    def _check_setup_ui(self, auto_fix: bool = False, required: bool = True) -> Dict[str, str]:
        """Playwright for the browser setup scripts, in its own environment. With ``required`` (require_ui),
        one that is missing or does not work is a FAIL that says what to do: the command to run, or, when
        RLM_SETUP_UI_PYTHON or a Chrome setting is in the way, what to change. Without it, as in a build, a WARN, and FAIL only when auto_fix_ui asked for it and it still does not work. After the
        WARN, a build goes on without Playwright only when the environment is MISSING:
        enable_document_builder_toggle runs its Robot suite and enable_revenue_insights changes nothing.
        A BROKEN one still stops both steps."""
        label = "Playwright (.venv-ui)"
        repo_root = Path(__file__).resolve().parents[1]
        state, detail = check_setup_ui(repo_root)
        if state == READY:
            return self._ok(label, detail)
        problem = self._fail if auto_fix or required else self._warn
        if not auto_fix or os.environ.get(PYTHON_VARIABLE) or is_borrowed(detail):
            return problem(label, f"{detail}\n  {how_to_set_up(state, detail)}")
        self.logger.info("[Playwright] Setting up .venv-ui and its browser — this may take a few minutes...")
        try:
            install_setup_ui(repo_root, start_over=state == BROKEN and not wrong_browser(detail))
        except Exception as exc:
            said = f"could not be set up: {exc}"
        else:
            state, detail = check_setup_ui(repo_root)
            if state == READY:
                return self._fixed(label, detail)
            said = f"set up, but {detail}"
        return problem(label, f"{said}\n  {how_to_set_up(state, detail)}" if required else said)

    def _check_cumulusci(self) -> Dict[str, str]:
        label = "CumulusCI"
        try:
            import cumulusci  # noqa: PLC0415

            ver_str = getattr(cumulusci, "__version__", "unknown")
            min_str = ".".join(str(x) for x in MIN_CCI)
            if _parse_version(ver_str) >= MIN_CCI:
                return self._ok(label, ver_str)
            return self._fail(label, f"{ver_str} — requires {min_str}+")
        except ImportError:
            return self._fail(label, "not importable in current environment")

    def _pinned_node_major(self) -> Optional[int]:
        """The Node major line in the repo's .nvmrc, or None without a readable bare major."""
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        try:
            with open(os.path.join(repo_root, ".nvmrc"), encoding="utf-8") as fh:
                value = fh.read().strip()
        except OSError:
            return None
        return int(value) if re.fullmatch(r"\d+", value) else None

    def _nvm_default_version(self) -> Optional[str]:
        """What nvm's `default` alias resolves to (`v24.22.0`, or `N/A`), or None without nvm.

        nvm.sh is found where .envrc and update-toolchain.sh look: Homebrew's, then nvm's own
        installer's in $NVM_DIR (default ~/.nvm), then $XDG_CONFIG_HOME/nvm.
        """
        nvm_dir = os.environ.get("NVM_DIR") or os.path.expanduser("~/.nvm")
        candidates = []
        # `brew shellenv` exports HOMEBREW_PREFIX; reading it saves starting Homebrew.
        homebrew = os.environ.get("HOMEBREW_PREFIX")
        prefix = os.path.join(homebrew, "opt", "nvm") if homebrew else ""
        if not prefix and shutil.which("brew"):
            try:
                prefix = subprocess.run(
                    ["brew", "--prefix", "nvm"], capture_output=True, text=True, timeout=20
                ).stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                prefix = ""
        if prefix:
            candidates.append((os.path.join(prefix, "nvm.sh"), nvm_dir))
        candidates.append((os.path.join(nvm_dir, "nvm.sh"), nvm_dir))
        xdg = os.environ.get("XDG_CONFIG_HOME")
        if xdg:
            candidates.append((os.path.join(xdg, "nvm", "nvm.sh"), os.path.join(xdg, "nvm")))
        found = next(((sh, d) for sh, d in candidates if os.path.isfile(sh) and os.path.getsize(sh)), None)
        if not found or not shutil.which("bash"):
            return None
        nvm_sh, nvm_dir = found
        result = subprocess.run(
            # `;`, not `&&`: Homebrew's nvm.sh returns 1 when it can't create $NVM_DIR or its
            # symlinks there, after nvm's functions are already loaded. A chain ending in `system`
            # is reported as `system` even with no system Node, where `nvm version default` says N/A.
            ["bash", "-c",
             '. "$1" --no-use; if [ "$(nvm_resolve_alias default 2>/dev/null)" = system ]; then echo system; '
             'else nvm version default; fi', "bash", nvm_sh],
            capture_output=True, text=True, timeout=30, env={**os.environ, "NVM_DIR": nvm_dir},
        )
        version = result.stdout.strip().splitlines()
        return version[-1].strip() if version else None

    @staticmethod
    def _system_node_version() -> Optional[str]:
        """`node --version` of the first node on PATH outside nvm's versions, or None."""
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            if "/versions/node/" in directory.replace(os.sep, "/") + "/":
                continue
            node = os.path.join(directory or ".", "node")
            if os.path.isfile(node) and os.access(node, os.X_OK):
                try:
                    out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    return None
                return out.stdout.strip() or None
        return None

    def _nvm_default_is_system(self) -> bool:
        """nvm's `default` resolves to `system` (False when nvm can't be asked)."""
        try:
            return self._nvm_default_version() == "system"
        except Exception:
            return False

    @staticmethod
    def _system_default_fix(pinned: int) -> str:
        """What to do about a `system` default whose system Node is missing or off the line: never a
        floating alias (it moves to whatever nvm installs next, which may have no `sf` yet)."""
        return (f"Install or update the system Node on line {pinned}, or choose an exact installed nvm "
                f"version on that line after checking it has your npm globals (`nvm ls {pinned}`, then "
                f"`nvm alias default v{pinned}.x.y` with that exact version)")

    def _nvm_default_note(self, pinned: int) -> Tuple[Optional[str], Optional[str]]:
        """(Why nvm's `default` alias needs fixing, or None; a remark that isn't a warning, or None).

        Nothing when it resolves to the pinned major, or nvm isn't installed (the Node check itself
        covers that). One that resolves to `system`, directly or through another alias, is the
        owner's choice of the system Node first, which the update script leaves alone: a remark
        when the system Node is on the pinned line, else a warning about that Node, never one whose
        fix is to run that script."""
        try:
            default = self._nvm_default_version()
        except Exception:
            return None, None
        if default is None:
            return None, None
        if default == "system":
            system = self._system_node_version()
            choice = "nvm's default alias resolves to 'system', the owner's choice, which the update script leaves alone"
            if not system:
                return (f"{choice}; but no node outside nvm is on PATH, so shells outside the repo get none. "
                        f"{self._system_default_fix(pinned)}"), None
            m = re.match(r"v?(\d+)\.", system)
            if m and int(m.group(1)) == pinned:
                return None, f"{choice}: shells outside the repo run the system Node, {system}"
            return (f"{choice}; but the system Node, which shells outside the repo run, is {system}, not "
                    f"the line pinned in .nvmrc ({pinned}). {self._system_default_fix(pinned)}"), None
        m = re.match(r"v?(\d+)\.", default)
        if m and int(m.group(1)) == pinned:
            return None, None
        return (
            f"nvm's default alias resolves to {default or 'nothing'}, not the line pinned in .nvmrc "
            f"({pinned}): shells outside the repo run that Node, and so does a shell started from a repo "
            f"shell when ~/.zshenv prepends it without the template's inherited-Node check "
            f"(docs/guides/dev-environment-setup.md). Run scripts/bash/update-toolchain.sh, which points "
            f"the alias at .nvmrc's line."
        ), None

    def _check_node(self) -> Dict[str, str]:
        """Node runs, and its major is the line pinned in .nvmrc.

        A lower major FAILs: it's below package.json's engines floor, and it's what a shell gets
        when .envrc couldn't select the pinned line and the shell's own default is an old Node.
        Its fix is the update script, except for a system Node under a `system` default, which
        that script leaves alone: then the system Node, or a verified exact nvm version.
        A higher major WARNs: it may work (a deliberate test of the next line), but the
        toolchain is verified on the pinned one. nvm's `default` alias resolving to another
        major WARNs too (skipped when nvm isn't installed): the repo shell is right, but a
        shell outside it, or one whose startup file prepends `default`, isn't. One resolving to
        `system` is the owner's choice: a remark naming the system Node when it is on the pinned
        line, a WARN (with no advice to run the update script) when it is not, or is missing.
        """
        label = "Node.js"
        try:
            result = subprocess.run(
                ["node", "--version"], capture_output=True, text=True, timeout=10
            )
            if result.returncode != 0:
                return self._warn(label, "installed but returned a non-zero exit code")
            version = result.stdout.strip()
            pinned = self._pinned_node_major()
            m = re.match(r"v?(\d+)\.", version)
            if pinned is None or not m:
                return self._ok(label, version)
            major = int(m.group(1))
            if major < pinned:
                running = shutil.which("node") or ""
                if "/versions/node/" not in running.replace(os.sep, "/") and self._nvm_default_is_system():
                    return self._fail(
                        label,
                        f"{version}, the system Node (nvm's default alias resolves to 'system', which the update "
                        f"script leaves alone), is below the line pinned in .nvmrc ({pinned}). "
                        f"{self._system_default_fix(pinned)}; in the repo, `direnv allow` if .envrc is blocked.",
                    )
                return self._fail(
                    label,
                    f"{version} is below the Node line pinned in .nvmrc ({pinned}). Run "
                    "scripts/bash/update-toolchain.sh, which installs it and sf under it (`nvm install "
                    f"{pinned}` only on a first-time setup, with no nvm Node yet), then `direnv allow` in the "
                    "repo if .envrc is blocked.",
                )
            note, remark = self._nvm_default_note(pinned)
            if major > pinned:
                return self._warn(
                    label,
                    f"{version}, not the line pinned in .nvmrc ({pinned}). It may work, but the toolchain is "
                    f"verified on {pinned}: the repo's .envrc selects it." + (f" Also, {note}" if note else ""),
                )
            if note:
                return self._warn(label, f"{version}; but {note}")
            return self._ok(label, f"{version} ({remark})" if remark else version)
        except FileNotFoundError:
            return self._warn(
                label,
                "not found — Node.js runs an npm-installed sf CLI and the LWC tooling (npm ci, Jest, ESLint); "
                "a standalone sf installer bundles its own Node, but the LWC tooling still needs one. "
                "Download from https://nodejs.org or use a version manager such as nvm "
                "(on macOS: brew install nvm && nvm install 26, the line pinned in .nvmrc).",
            )
        except Exception as exc:
            return self._warn(label, f"check failed: {exc}")

    @staticmethod
    def _sf_installs() -> List[str]:
        """Every distinct `sf` on PATH, first (the one that runs) first, by resolved path."""
        seen, found = set(), []
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            candidate = os.path.join(directory or ".", "sf")
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                real = os.path.realpath(candidate)
                if real not in seen:
                    seen.add(real)
                    found.append(candidate)
        return found

    @staticmethod
    def _sf_install_method(path: str) -> str:
        """How an `sf` was installed, from where it resolves; "" when it can't be told."""
        real = os.path.realpath(path).replace(os.sep, "/")
        # Homebrew first: its sf formula is an npm package, so a formula's path also holds node_modules.
        # Only the sf formula's own keg marks it (Apple Silicon, Intel and Linuxbrew alike): an npm global
        # under Homebrew's Node (/opt/homebrew/lib/node_modules), or under a Homebrew nvm whose NVM_DIR is
        # its keg (Cellar/nvm/...), is a plain npm install.
        if "/Cellar/sf/" in real:
            return "Homebrew"
        if "/node_modules/@salesforce/cli/" in real:
            return "npm"
        if real.endswith("/sf/bin/sf") or "/share/sf/client/" in real:
            return "standalone installer"
        return ""

    @staticmethod
    def _version_tuple(version: str) -> Tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", version))

    def _sf_version_of(self, path: str) -> str:
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20,
                                 check=True).stdout
        except Exception:  # incl. a nonzero exit: a failed probe's output is not its version
            return "unknown version"
        m = re.search(r"@salesforce/cli/(\d+\.\d+\.\d+)", out or "")
        return m.group(1) if m else "unknown version"

    def _sf_location_note(self, running_version: str) -> Tuple[str, str]:
        """(where the running sf is, plus any other copy on PATH; a warning or "").

        One second install is supported: the repo shell runs nvm's npm `sf` (`.envrc` puts nvm's
        Node first), and one standalone or Homebrew `sf` serves shells outside the repo, for
        example a managed workstation's own install. That passes while both report the same
        version. Anything else with more than one copy warns.
        """
        installs = self._sf_installs()
        if not installs:
            return "", ""
        method = self._sf_install_method(installs[0])
        where = f" at {installs[0]}" + (f" ({method})" if method else "")
        if len(installs) < 2:
            return where, ""
        others = [(p, self._sf_version_of(p), self._sf_install_method(p)) for p in installs[1:]]
        shown = "; ".join(f"{p} ({v}" + (f", {m}" if m else "") + ")" for p, v, m in others)
        guide = "see dev-environment-setup.md, Troubleshooting → More than one `sf` install"
        if method == "npm" and len(others) == 1 and others[0][2] in ("standalone installer", "Homebrew"):
            other_version, other_method = others[0][1], others[0][2]
            other_path = shlex.quote(others[0][0])  # pasteable even with spaces
            if other_version == "unknown version":
                return where, (
                    f"the {other_method} sf later on PATH could not report its version: {shown}. Run "
                    f"`{other_path} --version` from a shell outside the repo to see why ({guide})."
                )
            if other_version == running_version:
                return (
                    f"{where}; also on PATH: {shown}. Shells that start with it first, such as a login "
                    "shell outside the repo, run it",
                    "",
                )
            # The full path: a bare `sf` can still be the npm one, even outside the repo.
            update_other = f"`{other_path} update`" if other_method == "standalone installer" else "`brew upgrade sf`"
            if self._version_tuple(other_version) > self._version_tuple(running_version):
                fix = (
                    f"the one that runs is older: update it with `npm install -g @salesforce/cli`, or the "
                    f"update script"
                )
            else:
                fix = f"the {other_method} one is older: update it with {update_other}"
                if other_method == "Homebrew":
                    fix += (
                        " (if that upgrades nothing, `brew info sf` shows why: a pinned formula, or a "
                        "bottle that trails npm's latest, which clears once the bottle catches up)"
                    )
            return where, (
                f"the {other_method} sf later on PATH is a different version: {shown}; {fix}. Plugins are "
                f"shared ({guide})."
            )
        unclassified = not method or any(not m for _, _, m in others)
        hint = (
            "At least one install's method could not be told from its path. " if unclassified else ""
        ) + (
            "The supported setup is nvm's npm sf first (the repo shell, where `.envrc` puts nvm's Node "
            "first), then at most one standalone or Homebrew sf. If a non-npm sf runs here, `.envrc` may "
            "not be loaded (`direnv allow`), or this is a login shell that started in the repo, where "
            "the system and Homebrew paths land ahead of nvm's Node: open the terminal outside the "
            "repo, then `cd` in"
        )
        return where, (
            f"another sf is later on PATH: {shown}. `sf` runs the first; each update (`npm install -g`, "
            f"`brew upgrade sf`, or a standalone install's `<its path> update`) reaches only the install it targets, while plugins are shared. {hint} "
            f"({guide})."
        )

    def _check_sf_cli(self) -> Dict[str, str]:
        label = "Salesforce CLI (sf)"
        try:
            result = subprocess.run(
                ["sf", "--version"], capture_output=True, text=True, timeout=20
            )
            if result.returncode != 0:
                detail = (result.stderr or result.stdout or "").strip()
                msg = f"command failed (exit {result.returncode})"
                if detail:
                    msg += f": {detail[:200]}"
                return self._fail(label, msg)
            first_line = result.stdout.strip().split("\n")[0]
            match = re.search(r"@salesforce/cli/(\d+)\.(\d+)\.(\d+)", first_line)
            if match:
                major = int(match.group(1))
                ver_str = f"{match.group(1)}.{match.group(2)}.{match.group(3)}"
                where, shadowed = self._sf_location_note(ver_str)
                if major < MIN_SF_MAJOR:
                    return self._fail(label, f"{ver_str}{where} — requires v{MIN_SF_MAJOR}+")
                if shadowed:
                    return self._warn(label, f"{ver_str}{where}; {shadowed}")
                return self._ok(label, f"{ver_str}{where}")
            return self._ok(label, first_line)
        except FileNotFoundError:
            return self._fail(
                label,
                "not found — install from https://developer.salesforce.com/tools/salesforcecli",
            )
        except Exception as exc:
            return self._fail(label, f"check failed: {exc}")

    def _check_sfdmu(self, required_version: str, auto_fix: bool) -> Dict[str, str]:
        label = "SFDMU plugin"
        installed_ver = self._get_sfdmu_version()

        if installed_ver is None:
            if auto_fix:
                self.logger.info("[SFDMU] Plugin not installed. Installing now...")
                return self._install_or_update_sfdmu(label)
            return self._fail(
                label,
                "not installed — run: sf plugins install sfdmu",
            )

        req_tuple = _parse_version(required_version)
        if _parse_version(installed_ver) >= req_tuple:
            return self._ok(label, installed_ver)

        if auto_fix:
            self.logger.info(
                f"[SFDMU] {installed_ver} is below required {required_version}. Updating..."
            )
            return self._install_or_update_sfdmu(label, old_ver=installed_ver)

        return self._fail(
            label,
            f"{installed_ver} — requires {required_version}+. "
            "Run: sf plugins install sfdmu",
        )

    def _check_robot(self, auto_fix: bool = False) -> Dict[str, str]:
        label = "Robot Framework"
        try:
            import robot  # noqa: PLC0415

            ver_str = getattr(
                getattr(robot, "version", None), "VERSION", None
            ) or getattr(robot, "__version__", "unknown")
            return self._ok(label, ver_str)
        except ImportError:
            if auto_fix and self._install_robot_deps():
                try:
                    import importlib  # noqa: PLC0415
                    robot_mod = importlib.import_module("robot")
                    ver_str = getattr(
                        getattr(robot_mod, "version", None), "VERSION", None
                    ) or getattr(robot_mod, "__version__", "unknown")
                    return self._fixed(label, ver_str)
                except ImportError:
                    pass
            return self._fail(
                label,
                "not found in the CCI Python env — required for configure_revenue_settings "
                "and other robot tasks (enable_document_builder_toggle, enable_constraints_settings, "
                "enable_analytics_replication).\n"
                "  Fix: pipx runpip cumulusci install -r robot/requirements.txt",
            )

    def _check_selenium(self, auto_fix: bool = False) -> Dict[str, str]:
        label = "selenium"
        try:
            import selenium  # noqa: PLC0415

            ver_str = getattr(selenium, "__version__", "unknown")
            if _parse_version(ver_str) >= MIN_SELENIUM:
                return self._ok(label, ver_str)
            # Version too old — try auto-fix first
            if auto_fix and self._install_robot_deps():
                try:
                    import importlib  # noqa: PLC0415
                    for mod in list(sys.modules):
                        if mod == "selenium" or mod.startswith("selenium."):
                            sys.modules.pop(mod, None)
                    sel_mod = importlib.import_module("selenium")
                    new_ver = getattr(sel_mod, "__version__", "unknown")
                    if _parse_version(new_ver) >= MIN_SELENIUM:
                        return self._fixed(label, f"{ver_str} → {new_ver}")
                except ImportError:
                    pass
            return self._fail(
                label,
                f"{ver_str} — requires {MIN_SELENIUM_STR}+ (executable_path removed in 4.10; "
                "Service API required). Fix: pipx runpip cumulusci install -r robot/requirements.txt",
            )
        except ImportError:
            if auto_fix and self._install_robot_deps():
                try:
                    import importlib  # noqa: PLC0415
                    sel_mod = importlib.import_module("selenium")
                    ver_str = getattr(sel_mod, "__version__", "unknown")
                    if _parse_version(ver_str) >= MIN_SELENIUM:
                        return self._fixed(label, ver_str)
                except ImportError:
                    pass
            return self._fail(
                label,
                "not found in the CCI Python env — required for all robot tasks.\n"
                "  Fix: pipx runpip cumulusci install -r robot/requirements.txt",
            )

    def _check_selenium_library(self, auto_fix: bool = False) -> Dict[str, str]:
        label = "SeleniumLibrary"
        try:
            import SeleniumLibrary  # noqa: PLC0415,N813

            ver_str = getattr(SeleniumLibrary, "__version__", "unknown")
            return self._ok(label, ver_str)
        except ImportError:
            if auto_fix and self._install_robot_deps():
                try:
                    import importlib  # noqa: PLC0415
                    sl_mod = importlib.import_module("SeleniumLibrary")
                    ver_str = getattr(sl_mod, "__version__", "unknown")
                    return self._fixed(label, ver_str)
                except ImportError:
                    pass
            return self._fail(
                label,
                "not found in the CCI Python env — required for all robot tasks.\n"
                "  Fix: pipx runpip cumulusci install -r robot/requirements.txt",
            )

    def _check_webdriver_manager(self, auto_fix: bool = False) -> Dict[str, str]:
        label = "webdriver-manager"
        try:
            import webdriver_manager  # noqa: PLC0415

            ver_str = getattr(webdriver_manager, "__version__", "unknown")
            return self._ok(label, ver_str)
        except ImportError:
            if auto_fix and self._install_robot_deps():
                try:
                    import importlib  # noqa: PLC0415
                    wdm_mod = importlib.import_module("webdriver_manager")
                    ver_str = getattr(wdm_mod, "__version__", "unknown")
                    return self._fixed(label, ver_str)
                except ImportError:
                    pass
            return self._warn(
                label,
                "not installed (optional) — ChromeDriver will be resolved from PATH instead. "
                "Install to enable automatic ChromeDriver management.\n"
                "  Fix: pipx runpip cumulusci install webdriver-manager",
            )

    # WebDriverManager.py's first default-lookup location; an attribute so tests
    # can isolate themselves from a host that has one (e.g. the Docker image).
    _system_chromedriver = "/usr/bin/chromedriver"
    _version_timeout = 30  # seconds allowed for ``<binary> --version``

    @staticmethod
    def _is_executable(path: Optional[str]) -> bool:
        return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)

    @staticmethod
    def _chrome_override() -> Tuple[Optional[str], Optional[str]]:
        """Return (env var name, path) of the browser override the Robot helpers use.

        Mirrors ChromeOptionsHelper/ChromeDebugHelper: CHROME_BINARY wins,
        CHROME_BIN (CI/Docker) is the fallback.
        """
        for var in ("CHROME_BINARY", "CHROME_BIN"):
            value = os.environ.get(var)
            if value:
                return var, value
        return None, None

    def _resolve_chrome_binary(self) -> Optional[str]:
        """Return the Chrome/Chromium executable Robot will launch, or None."""
        _, override = self._chrome_override()
        if override:
            return override if self._is_executable(override) else None
        candidates = [
            "/usr/bin/google-chrome",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/usr/bin/chrome",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
        for path in candidates:
            if self._is_executable(path):
                return path
        for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
            found = shutil.which(name)
            if found:
                return found
        return None

    def _resolve_chromedriver(self) -> Optional[str]:
        """Return the ChromeDriver path WebDriverManager.py would pick, or None
        when it would fall through to webdriver-manager."""
        override = os.environ.get("CHROMEDRIVER_PATH")
        if self._is_executable(override):
            return override
        if self._is_executable(self._system_chromedriver):
            return self._system_chromedriver
        return shutil.which("chromedriver")

    def _check_chrome_chromium(self) -> Dict[str, str]:
        """Check for Chrome or Chromium browser (required for headless robot tasks)."""
        label = "Chrome/Chromium"
        # An explicit override is what the Robot helpers launch — no fallback.
        var, override = self._chrome_override()
        if override:
            if self._is_executable(override):
                return self._ok(label, f"{override} (from {var})")
            return self._fail(
                label,
                f"{var} is set to {override!r}, which is not an executable file — "
                "Robot tasks will fail to launch the browser.\n"
                f"  Fix: point {var} at the browser executable, or unset it",
            )
        # Common paths
        found = self._resolve_chrome_binary()
        if found:
            return self._ok(label, found)
        return self._fail(
            label,
            "not found — Chrome or Chromium is required for all robot tasks (headless mode via --headless=new).\n"
            "  Install (macOS): brew install --cask google-chrome\n"
            "  Or (Linux): install your distribution's chromium or google-chrome package",
        )

    def _check_chromedriver(self, auto_fix: bool = False) -> Dict[str, str]:
        """Check for ChromeDriver (required for headless robot tasks)."""
        label = "ChromeDriver"
        # Explicit override (WebDriverManager.py ignores it when invalid, so an
        # invalid one is only a warning when the default lookup still finds a driver)
        override = os.environ.get("CHROMEDRIVER_PATH")
        if override:
            if self._is_executable(override):
                return self._ok(label, f"{override} (from CHROMEDRIVER_PATH)")
            fallback = self._check_chromedriver_default(label, auto_fix)
            if fallback["status"] == FAIL:
                return self._fail(
                    label,
                    f"CHROMEDRIVER_PATH is set to {override!r}, which is not an executable file, "
                    "and no other ChromeDriver was found — Robot tasks will fail to start the browser.\n"
                    "  Fix: point CHROMEDRIVER_PATH at the chromedriver executable",
                )
            return self._warn(
                label,
                f"CHROMEDRIVER_PATH is set to {override!r}, which is not an executable file — "
                f"it is ignored; using {fallback['detail']}.\n"
                "  Fix: point CHROMEDRIVER_PATH at the chromedriver executable, or unset it",
            )
        result = self._check_chromedriver_default(label, auto_fix)
        # FIXED is logged where it is built; a plain PASS or FAIL is not.
        if result["status"] == PASS:
            return self._ok(label, result["detail"])
        if result["status"] == FAIL:
            return self._fail(label, result["detail"])
        return result

    @staticmethod
    def _webdriver_manager_available() -> bool:
        try:
            import webdriver_manager  # noqa: F401, PLC0415
            return True
        except ImportError:
            return False

    def _check_chromedriver_default(self, label: str, auto_fix: bool) -> Dict[str, str]:
        """Default driver lookup, in WebDriverManager.py's order. A PASS or FAIL
        is returned unlogged so the caller can fold it into an override result."""
        # System chromedriver
        if self._is_executable(self._system_chromedriver):
            return {"label": label, "status": PASS, "detail": self._system_chromedriver}
        # PATH
        path_chromedriver = shutil.which("chromedriver")
        if path_chromedriver:
            return {"label": label, "status": PASS, "detail": path_chromedriver}
        # webdriver-manager can download at runtime
        if self._webdriver_manager_available():
            return {"label": label, "status": PASS, "detail": "via webdriver-manager (downloads at runtime)"}
        # Try auto-fix (installs webdriver-manager via robot/requirements.txt)
        if auto_fix and self._install_robot_deps():
            try:
                import importlib  # noqa: PLC0415
                importlib.import_module("webdriver_manager")
                return self._fixed(label, "via webdriver-manager (downloads ChromeDriver at runtime)")
            except ImportError:
                pass
        return {
            "label": label,
            "status": FAIL,
            "detail": "not found — ChromeDriver is required for all robot tasks.\n"
            "  Fix: pipx runpip cumulusci install webdriver-manager (downloads ChromeDriver at runtime)\n"
            "  Or: brew install chromedriver",
        }

    def _binary_major_version(self, path: str) -> Tuple[Optional[int], Optional[str]]:
        """Run ``<path> --version``; return (major, None), or (None, reason).

        The reason starts with "cannot run" when the binary does not run
        cleanly: it cannot be spawned (wrong architecture, missing
        interpreter), exits nonzero (e.g. a missing shared library), or times
        out. That is distinct from a clean exit whose output merely has no
        recognisable version.
        """
        try:
            result = subprocess.run(
                [path, "--version"], capture_output=True, text=True, timeout=self._version_timeout
            )
        except OSError as exc:
            return None, f"cannot run {path}: {exc.strerror or exc}"
        except subprocess.TimeoutExpired:
            return None, f"cannot run {path}: --version timed out after {self._version_timeout}s"
        except subprocess.SubprocessError as exc:
            return None, f"could not read the version of {path}: {exc}"
        if result.returncode != 0:
            stderr = (result.stderr or "").strip().splitlines()
            reason = f": {stderr[0]}" if stderr else ""
            return None, f"cannot run {path}: --version exited {result.returncode}{reason}"
        match = re.search(r"(\d+)\.\d+\.\d+", f"{result.stdout or ''}\n{result.stderr or ''}")
        if match:
            return int(match.group(1)), None
        return None, f"could not read the version of {path}"

    def _check_chrome_driver_versions(self) -> Optional[Dict[str, str]]:
        """Flag a Chrome/ChromeDriver major-version mismatch.

        FAIL when the browser comes from CHROME_BINARY/CHROME_BIN: the helpers
        launch exactly that binary, so the mismatch is a certain startup
        failure. WARN otherwise, because the browser path is this check's
        guess at what ChromeDriver will find. When the driver would come from
        webdriver-manager, there is nothing to compare: that is fine for stock
        Chrome (webdriver-manager matches it), but WARN under a browser
        override, since webdriver-manager is never told about the alternate
        binary and sizes the driver for stock Chrome. Skipped (returns None)
        when either side is otherwise unresolved.
        """
        label = "Chrome/ChromeDriver versions"
        var, override = self._chrome_override()
        chrome = self._resolve_chrome_binary()
        driver = self._resolve_chromedriver()
        if not chrome:
            return None
        chrome_major, chrome_error = self._binary_major_version(chrome)
        # An explicitly selected binary that cannot be spawned is exactly what
        # Selenium will try to start, so that is a certain failure.
        unrunnable = (
            "{} — Robot tasks will fail to start the browser.\n"
            "  Fix: make sure `<binary> --version` runs (e.g. a build for this machine's "
            "architecture, with its libraries installed), or unset the override"
        )
        if override and chrome_error and chrome_error.startswith("cannot run"):
            return self._fail(label, unrunnable.format(chrome_error))
        if override and not driver:
            return self._warn(
                label,
                f"{var} selects {override}, but no ChromeDriver is set — webdriver-manager "
                "picks a driver for the stock Chrome install, not for this binary.\n"
                "  Fix: set CHROMEDRIVER_PATH to the driver that matches it",
            )
        if not driver:
            return None
        driver_major, driver_error = self._binary_major_version(driver)
        explicit_driver = driver == os.environ.get("CHROMEDRIVER_PATH")
        if explicit_driver and driver_error and driver_error.startswith("cannot run"):
            return self._fail(label, unrunnable.format(driver_error))
        if chrome_error or driver_error:
            return self._warn(label, chrome_error or driver_error)
        if chrome_major != driver_major:
            certain = bool(self._chrome_override()[1])
            report = self._fail if certain else self._warn
            outcome = "the browser will fail to start" if certain else "the browser will likely fail to start"
            return report(
                label,
                f"Chrome {chrome_major} ({chrome}) does not match ChromeDriver "
                f"{driver_major} ({driver}) — {outcome}.\n"
                "  Fix: install the matching driver, or set CHROME_BINARY and "
                "CHROMEDRIVER_PATH to a matching pair (e.g. Chrome for Testing)",
            )
        return self._ok(label, f"both major version {chrome_major}")

    def _check_urllib3(self, auto_fix: bool = False) -> Dict[str, str]:
        label = "urllib3"
        try:
            import urllib3  # noqa: PLC0415

            ver_str = getattr(urllib3, "__version__", "unknown")
            if _parse_version(ver_str) >= MIN_URLLIB3:
                return self._ok(label, ver_str)

            if auto_fix:
                self.logger.info(
                    f"[urllib3] {ver_str} is below {MIN_URLLIB3_STR}. Running pipx runpip..."
                )
                return self._fix_urllib3(label, old_ver=ver_str)

            return self._warn(
                label,
                f"{ver_str} is below the minimum {MIN_URLLIB3_STR} — known security vulnerabilities (CVE-2026-21441).\n"
                f'  Fix: pipx runpip cumulusci install "urllib3>={MIN_URLLIB3_STR}"',
            )
        except ImportError:
            if auto_fix:
                self.logger.info("[urllib3] Not found in CCI env. Running pipx runpip...")
                return self._fix_urllib3(label)
            return self._warn(
                label,
                "not found in the CCI Python env.\n"
                f'  Fix: pipx runpip cumulusci install "urllib3>={MIN_URLLIB3_STR}"',
            )

    def _fix_urllib3(self, label: str, old_ver: Optional[str] = None) -> Dict[str, str]:
        try:
            result = subprocess.run(
                ["pipx", "runpip", "cumulusci", "install", f"urllib3>={MIN_URLLIB3_STR}"],
                capture_output=True,
                text=True,
                timeout=180,
            )
            if result.returncode != 0:
                err = result.stderr.strip() or result.stdout.strip()
                return self._warn(
                    label,
                    f"auto-fix failed: {err}\n"
                    f'  Fix: pipx runpip cumulusci install "urllib3>={MIN_URLLIB3_STR}"',
                )
            # Clear cached urllib3 modules so import_module reads from disk, not from
            # the already-loaded (old) entries in sys.modules.
            try:
                import importlib  # noqa: PLC0415
                for name in list(sys.modules):
                    if name == "urllib3" or name.startswith("urllib3."):
                        sys.modules.pop(name, None)
                urllib3 = importlib.import_module("urllib3")
                new_ver = getattr(urllib3, "__version__", "unknown")
            except Exception:
                new_ver = "unknown"
            detail = f"updated {old_ver} → {new_ver}" if old_ver else f"installed {new_ver}"
            self.logger.warning(
                "[urllib3] Auto-fix applied; a restart of this process may be required for the "
                "upgrade to take full effect in libraries that imported the old urllib3 version."
            )
            return self._fixed(label, detail)
        except Exception as exc:
            return self._warn(
                label,
                f"auto-fix failed: {exc}\n"
                f'  Fix: pipx runpip cumulusci install "urllib3>={MIN_URLLIB3_STR}"',
            )

    # ── Robot helpers ─────────────────────────────────────────────────────────

    def _install_robot_deps(self) -> bool:
        """Run ``pipx runpip cumulusci install -r robot/requirements.txt`` at most once per session.

        The venv's own pip, not ``pipx inject``: pipx 1.21+ refuses an inject that breaks
        CumulusCI's declared requirements (CCI 4.11.0 declares selenium<4 and
        SeleniumLibrary<6), and an injection it records blocks the next ``pipx upgrade``.
        pip installs the repo's pins and only warns about the conflict, exiting 0.

        Returns True if the install succeeded (or had already succeeded), False on failure.
        After the first attempt (success or failure) ``self._robot_deps_attempted`` is set so
        subsequent check methods skip a redundant retry and log consistently.
        """
        if self._robot_deps_attempted:
            return self._robot_deps_fixed
        self._robot_deps_attempted = True

        requirements_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "robot",
            "requirements.txt",
        )
        if not os.path.isfile(requirements_path):
            self.logger.error(
                f"[Robot] requirements file not found: {requirements_path}"
            )
            return False

        self.logger.info(
            "[Robot] Installing robot dependencies via pipx runpip "
            "(robot/requirements.txt) — this may take a moment..."
        )
        try:
            result = subprocess.run(
                ["pipx", "runpip", "cumulusci", "install", "-r", requirements_path],
                capture_output=True,
                text=True,
                timeout=300,
            )
            if result.returncode != 0:
                err = (result.stderr or result.stdout or "").strip()
                self.logger.error(f"[Robot] pipx runpip failed: {err}")
                return False

            # Evict cached module entries so subsequent imports resolve from the
            # freshly installed packages. Include urllib3 because robot/requirements.txt
            # pins urllib3>=2.6.3 and the in-memory version may be stale.
            prefixes = ("robot", "SeleniumLibrary", "webdriver_manager", "urllib3")
            for name in list(sys.modules):
                if any(name == p or name.startswith(p + ".") for p in prefixes):
                    sys.modules.pop(name, None)

            self._robot_deps_fixed = True
            return True
        except Exception as exc:
            self.logger.error(f"[Robot] pipx runpip failed: {exc}")
            return False

    # ── SFDMU helpers ─────────────────────────────────────────────────────────

    def _get_sfdmu_version(self) -> Optional[str]:
        """Return the installed SFDMU version string, or None if not found."""
        # Try JSON output first (structured, reliable)
        try:
            result = subprocess.run(
                ["sf", "plugins", "--json"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                plugins = json.loads(result.stdout)
                for plugin in plugins:
                    if "sfdmu" in plugin.get("name", "").lower():
                        return plugin.get("version")
        except Exception:
            pass

        # Fall back to plain text output
        try:
            result = subprocess.run(
                ["sf", "plugins"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    if "sfdmu" in line.lower():
                        match = re.search(r"(\d+\.\d+\.\d+)", line)
                        if match:
                            return match.group(1)
        except Exception:
            pass

        return None

    def _install_or_update_sfdmu(
        self, label: str, old_ver: Optional[str] = None
    ) -> Dict[str, str]:
        try:
            result = subprocess.run(
                ["sf", "plugins", "install", "sfdmu"],
                capture_output=True,
                text=True,
                timeout=180,
            )
            if result.returncode != 0:
                return self._fail(
                    label,
                    f"auto-install/update failed: {sf_error_detail(result)}",
                )
            new_ver = self._get_sfdmu_version() or "unknown"
            detail = f"updated {old_ver} → {new_ver}" if old_ver else f"installed {new_ver}"
            return self._fixed(label, detail)
        except Exception as exc:
            return self._fail(label, f"auto-install/update failed: {exc}")

    # ── summary ───────────────────────────────────────────────────────────────

    def _log_summary(self, results: List[Dict[str, str]]) -> None:
        passed = [r for r in results if r["status"] == PASS]
        fixed = [r for r in results if r["status"] == FIXED]
        warned = [r for r in results if r["status"] == WARN]
        failed = [r for r in results if r["status"] == FAIL]

        self.logger.info("")
        self.logger.info("=" * 60)
        self.logger.info("Setup Validation Summary")
        self.logger.info("=" * 60)
        self.logger.info(f"  Passed   : {len(passed)}")
        if fixed:
            self.logger.info(f"  Fixed    : {len(fixed)}")
        if warned:
            self.logger.info(f"  Warnings : {len(warned)}")
        if failed:
            self.logger.error(f"  Failed   : {len(failed)}")
        self.logger.info("=" * 60)

        if fixed:
            self.logger.info("Auto-fixed:")
            for r in fixed:
                self.logger.info(f"  {r['label']}: {r['detail']}")

        if warned:
            self.logger.warning("Warnings (non-blocking):")
            for r in warned:
                self.logger.warning(f"  {r['label']}: {r['detail']}")

        if failed:
            self.logger.error("Failures (blocking):")
            for r in failed:
                self.logger.error(f"  {r['label']}: {r['detail']}")
        else:
            self.logger.info("All required checks passed.")

    # ── result constructors ───────────────────────────────────────────────────

    def _ok(self, label: str, detail: str) -> Dict[str, str]:
        self.logger.info(f"  [PASS]  {label}: {detail}")
        return {"label": label, "status": PASS, "detail": detail}

    def _warn(self, label: str, detail: str) -> Dict[str, str]:
        self.logger.warning(f"  [WARN]  {label}: {detail}")
        return {"label": label, "status": WARN, "detail": detail}

    def _fail(self, label: str, detail: str) -> Dict[str, str]:
        self.logger.error(f"  [FAIL]  {label}: {detail}")
        return {"label": label, "status": FAIL, "detail": detail}

    def _fixed(self, label: str, detail: str) -> Dict[str, str]:
        self.logger.info(f"  [FIXED] {label}: {detail}")
        return {"label": label, "status": FIXED, "detail": detail}

    # ── utility ───────────────────────────────────────────────────────────────

    def _bool_option(self, key: str, default: bool) -> bool:
        """soql_utils.option_flag: None, blank or whitespace is `default`, padded text is read, and a
        list or a value outside CumulusCI's vocabulary is refused by name. (It was "anything but
        false/0/no is true", so " false ", "off" and "maybe" all read true.)"""
        return option_flag(self.options.get(key), key, TaskOptionsError, default)
