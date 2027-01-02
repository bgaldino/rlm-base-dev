#!/usr/bin/env python3
"""The build gives each scratch org a random password that nothing logs, returns, keeps or types.

    python tests/setup_ui/test_scratch_org_password.py

No org. The checks on the Apex script, on cumulusci.yml and on typing name a file and a rule, and do
not quote what is there: a line that breaks a rule can hold a password, and the output of this suite
reaches the public log of a workflow. They pass ``check`` such names only. That holds for those checks,
not for every error: a file that can't be read as YAML, or an unexpected argument to the stand-in for
cci, is shown as it is.
"""
import contextlib
import io
import logging
import os
import re
import sys
import tempfile
import types
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.append(str(REPO / "scripts"))

from tasks import robot_utils  # noqa: E402  (these two before cumulusci, which hides the folder)
from tasks import rlm_set_scratch_org_password as module  # noqa: E402

import yaml  # noqa: E402
from cumulusci.cli.task import RunTaskCommand  # noqa: E402
from cumulusci.core.config import TaskConfig  # noqa: E402

import scratch_password  # noqa: E402
from _harness import Harness  # noqa: E402

TASK = "set_scratch_org_password"
SCRIPT = "scripts/apex/setScratchOrgPassword.apex"
MARKER = "Marker" + "Value" * 3  # stands for a password wherever a test breaks a rule on purpose

harness = Harness("scratch org password")


def check(label, problems):
    """Pass when there are no problems. Each one is "file:line: rule"."""
    harness.check(label, not problems, "; ".join(problems))


# ── the Apex script ──────────────────────────────────────────────────────────────────────────────

_COMMENT_OR_TEXT = re.compile(r"'(?:\\.|[^'\\\n])*'|//[^\n]*|/\*.*?\*/", re.DOTALL)
# The value is made where it is used: random bytes as hex, then an upper case letter and a symbol
# for orgs whose policy asks for them. With one statement there is no variable, no debug line and no
# catch, and a text long enough to be a password does not fit the pattern.
_ONLY_STATEMENT = re.compile(
    r"\s*(?i:System\.setPassword)\(\s*(?i:UserInfo\.getUserId)\(\)\s*,"
    r"\s*(?i:EncodingUtil\.convertToHex)\(\s*(?i:Crypto\.generateAesKey)\(\s*256\s*\)\s*\)"
    r"\s*\+\s*'[A-Z][^\w\s'\\]'\s*\)\s*;\s*"
)


def _without_comments(source):
    """``source`` with each comment blanked, its line breaks kept; quoted text is left alone."""
    def blank(match):
        return match.group(0) if match.group(0).startswith("'") else "\n" * match.group(0).count("\n")
    return _COMMENT_OR_TEXT.sub(blank, source)


def script_problems(source):
    code = _without_comments(source)
    if _ONLY_STATEMENT.fullmatch(code):
        return []
    if not code.strip():
        return [f"{SCRIPT}:1: it runs nothing"]
    line = code[:len(code) - len(code.lstrip())].count("\n") + 1
    return [f"{SCRIPT}:{line}: it must be one statement that passes a value made from "
            "Crypto.generateAesKey(256) straight to System.setPassword"]


def test_the_script_passes_a_random_value_straight_to_the_platform():
    check("the script is that one statement", script_problems((REPO / SCRIPT).read_text(encoding="utf-8")))


def test_the_script_check_fails_for_each_way_to_break_it():
    made = "EncodingUtil.convertToHex(Crypto.generateAesKey(256)) + 'A!'"
    good = f"// why\nSystem.setPassword(UserInfo.getUserId(), {made});\n"
    check("the approved statement passes", script_problems(good))
    call = good.splitlines()[1]
    broken = {
        "a fixed value": good.replace(made, f"'{MARKER}'"),
        "a fixed value in a variable": f"String p = '{MARKER}';\nSystem.setPassword(UserInfo.getUserId(), p);",
        "a long fixed ending": good.replace("'A!'", f"'{MARKER}'"),
        "a random value in a variable": f"String p = {made};\nSystem.setPassword(UserInfo.getUserId(), p);",
        "a debug line": f"{good}System.debug('done');",
        "a debug line in other capitals": f"{good}system.DEBUG('done');",
        "a failure that is caught": f"try {{ {call} }} catch (Exception e) {{ System.debug(e.getMessage()); }}",
        "the call in a line comment": f"// {call}",
        "the call in a block comment": f"/* {call} */",
        "the call in a text": f"String s = '{call.replace(chr(39), '')}';",
        "another user": good.replace("UserInfo.getUserId()", "someoneElse"),
        "a shorter key": good.replace("256", "128"),
        "an empty script": "",
    }
    for name, source in broken.items():
        found = script_problems(source)
        harness.check(f"found: {name}", found)
        harness.check(f"and its message does not show the line: {name}", MARKER not in " ".join(found))


# ── the task ─────────────────────────────────────────────────────────────────────────────────────

BEFORE, AFTER = "2026-01-01T10:00:00.000+0000", "2026-01-01T10:00:05.000+0000"
DONE = {"compiled": True, "success": True}
REFUSED = {"compiled": True, "success": False, "exceptionMessage": "refused here", "exceptionStackTrace": ""}


class FakeOrg:
    """Stands for CumulusCI's org config and for the org. ``sent`` lists everything that reached it, in order."""

    username, org_id, user_id = "admin@example.com", "00D000000000001", "005000000000001"
    installed_packages, namespace = {}, None

    def __init__(self, scratch=True, dates=(BEFORE, AFTER), result=DONE):
        if scratch is not None:
            self.scratch = scratch
        self.dates, self.result, self.sent = list(dates), result, []

    def __getattr__(self, name):  # CumulusCI's config answers None for a key it does not have
        if name.startswith("__"):
            raise AttributeError(name)
        return None

    @contextlib.contextmanager
    def save_if_changed(self):
        yield

    def refresh_oauth_token(self, _keychain):
        self.sent.append("sign in")

    # The two clients the task is given.
    base_url = "https://example.invalid/tooling/"

    def query(self, soql):
        self.sent.append(soql)
        return {"records": [{"LastPasswordChangeDate": self.dates.pop(0)}]}

    def _call_salesforce(self, method, url, params):
        self.sent.append(("apex", params["anonymousBody"]))
        return types.SimpleNamespace(json=lambda: self.result, raise_for_status=lambda: None)


def run_task(org, options=None, command_line=None):
    """Run the task as a flow does, or as ``cci task run`` does with ``command_line``.

    Returns (error or None, what it logged).
    """
    project = types.SimpleNamespace(repo_root=str(REPO), project__package__namespace=None, keychain=None,
                                    project__package__api_version="68.0")
    logs = io.StringIO()
    handler = logging.StreamHandler(logs)
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)

    class Task(module.SetScratchOrgPassword):
        def _init_api(self, base_url=None):
            return org

        def _init_bulk(self):
            return None

    config = TaskConfig({"options": options or {}})
    error = None
    try:
        if command_line is None:
            Task(project, config, org)()
        else:
            # CumulusCI's own command: its options, its parsing, and what it then hands to the task.
            config.project_config, config.get_class = project, lambda: Task
            project.get_task = lambda _name: config
            runtime = types.SimpleNamespace(project_config=project, _load_keychain=lambda: None,
                                            get_org=lambda name, fail_if_missing: (name, org), alert=lambda _text: None)
            command = RunTaskCommand().get_command(types.SimpleNamespace(obj=runtime), TASK)
            command.main(command_line, standalone_mode=False)
    except Exception as exc:
        error = exc
    finally:
        root.removeHandler(handler)
        root.setLevel(level)
    return error, logs.getvalue()


def test_the_task_runs_the_script_and_reads_the_change_back():
    org = FakeOrg()
    error, logs = run_task(org)
    harness.check("it passes", error is None, type(error).__name__)
    kinds = [item[0] if isinstance(item, tuple) else item.split()[0] for item in org.sent]
    harness.equal("it signs in, reads the date, runs the script, reads the date again",
                  kinds, ["sign", "SELECT", "apex", "SELECT"])
    ran = [item[1] for item in org.sent if isinstance(item, tuple)]
    harness.check("what it runs is the script", ran == [(REPO / SCRIPT).read_text(encoding="utf-8")])
    reads = [item for item in org.sent if isinstance(item, str) and item.startswith("SELECT")]
    harness.check("both reads are of the running user's own date",
                  all("LastPasswordChangeDate" in soql and org.user_id in soql for soql in reads))
    harness.check("the log holds nothing of the script", "setPassword" not in logs and "generateAesKey" not in logs)


def test_the_task_passes_for_a_user_who_never_changed_it():
    harness.check("no date before", run_task(FakeOrg(dates=(None, AFTER)))[0] is None)


def test_the_task_refuses_an_org_that_is_not_a_scratch_org():
    for scratch in (False, None):
        org = FakeOrg(scratch=scratch)
        error, _ = run_task(org)
        harness.check(f"refused (scratch={scratch})", "not a scratch org" in str(error))
        harness.check(f"nothing was sent, not even the sign-in (scratch={scratch})", org.sent == [])


def test_the_task_fails_when_the_password_was_not_set():
    error, _ = run_task(FakeOrg(result=REFUSED))
    harness.check("a refusal by Salesforce fails the task", "refused here" in str(error))
    for name, dates in {"the date stayed": (BEFORE, BEFORE), "the date went back": (AFTER, BEFORE),
                        "no date after": (None, None)}.items():
        error, _ = run_task(FakeOrg(dates=dates))
        harness.check(f"{name}: the task fails", "LastPasswordChangeDate" in str(error))


def test_the_command_line_runs_the_task():
    org = FakeOrg()
    error, _ = run_task(org, command_line=["--org", "my-scratch"])
    harness.check("cci task run, with only --org, passes", error is None, type(error).__name__)
    harness.equal("and it signs in, reads, runs the script and reads again", len(org.sent), 4)


def test_the_task_takes_no_options():
    harness.check("the command line offers none", module.SetScratchOrgPassword.task_options == {})
    org = FakeOrg()
    error, logs = run_task(org, command_line=["--org", "my-scratch", "-o", "apex", MARKER])
    harness.check("the command line refuses one", "apex" in str(error) and org.sent == [])
    harness.check("without showing its value", MARKER not in f"{error}{logs}")
    script = (REPO / SCRIPT).read_text(encoding="utf-8")
    for name in ("apex", "param1", "path"):  # each could carry a value into the request or a log
        org = FakeOrg()
        error, logs = run_task(org, {name: MARKER})
        harness.check(f"{name} from a flow changes nothing", error is None and ("apex", script) in org.sent)
        harness.check(f"{name}: its value is not sent or shown", MARKER not in f"{org.sent}{error}{logs}")


# ── the build ────────────────────────────────────────────────────────────────────────────────────

def wiring_problems(cci):
    """Where cumulusci.yml would skip the change, let it fail unseen, or run something else."""
    found = []
    task = cci["tasks"].get(TASK) or {}
    if task.get("class_path") != "tasks.rlm_set_scratch_org_password.SetScratchOrgPassword":
        found.append(f"task {TASK}: it does not use the class that checks the change")
    if task.get("options"):
        found.append(f"task {TASK}: it has options")
    for name in ("prepare_core", "prepare_snapshot_org"):
        steps = [step for step in cci["flows"][name]["steps"].values() if step.get("task") == TASK]
        if len(steps) != 1:
            found.append(f"flow {name}: {len(steps)} steps run {TASK}, not 1")
    for name, flow in cci["flows"].items():
        for number, step in flow["steps"].items():
            if step.get("task") == TASK:
                if step.get("when") != "org_config.scratch":
                    found.append(f"flow {name}, step {number}: not limited to scratch orgs")
                if step.get("options"):
                    found.append(f"flow {name}, step {number}: it has options")
            if step.get("task") == TASK or step.get("flow") == "prepare_core":
                if step.get("ignore_failure"):
                    found.append(f"flow {name}, step {number}: a failure is ignored")
    if not any(step.get("flow") == "prepare_core" for step in cci["flows"]["prepare_rlm_org"]["steps"].values()):
        found.append("flow prepare_rlm_org: it does not run prepare_core")
    return found


def _cci():
    return yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))


def test_the_build_runs_the_task_and_stops_when_it_fails():
    check("cumulusci.yml", wiring_problems(_cci()))


def test_the_build_check_fails_for_each_way_to_break_it():
    def steps(cci, flow, wanted):
        return [step for step in cci["flows"][flow]["steps"].values() if step.get(wanted[0]) == wanted[1]]

    def each(change):
        def apply(cci):
            for flow in ("prepare_core", "prepare_snapshot_org"):
                for step in steps(cci, flow, ("task", TASK)):
                    change(step)
        return apply

    broken = {
        "the step is gone from the normal build":
            lambda cci: steps(cci, "prepare_core", ("task", TASK))[0].update(task="None"),
        "both steps ignore a failure": each(lambda step: step.update(ignore_failure=True)),
        "the whole sub-flow ignores a failure":
            lambda cci: steps(cci, "prepare_rlm_org", ("flow", "prepare_core"))[0].update(ignore_failure=True),
        "the steps run on every org": each(lambda step: step.pop("when")),
        "a step passes a value": each(lambda step: step.update(options={"apex": MARKER})),
        "the task is the plain Apex task again":
            lambda cci: cci["tasks"][TASK].update(class_path="cumulusci.tasks.apex.anon.AnonymousApexTask"),
    }
    for name, change in broken.items():
        cci = _cci()
        change(cci)
        found = wiring_problems(cci)
        harness.check(f"found: {name}", found)
        harness.check(f"and its message shows no value: {name}", MARKER not in " ".join(found))


# ── when a browser step still meets "Change Your Password" ───────────────────────────────────────

FAKE_CCI = """#!/bin/sh
echo "$PWD|$*" >> "$FAKE_CCI_LOG"
echo "As user: admin"
if [ -n "$FAKE_CCI_FAILS" ]; then echo "Error: refused here" >&2; echo >&2; exit 1; fi
"""


@contextlib.contextmanager
def browser_step(fails=False, cci=True, **left_over):
    """What a browser step runs in: a stand-in for cci. Yields its calls."""
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder, "calls")
        log.write_text("")
        if cci:
            Path(folder, "cci").write_text(FAKE_CCI)
            Path(folder, "cci").chmod(0o755)
        env = {"PATH": f"{folder}{os.pathsep}/usr/bin{os.pathsep}/bin", "FAKE_CCI_LOG": str(log), **left_over}
        if fails:
            env["FAKE_CCI_FAILS"] = "1"
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(scratch_password, "_ran", False):
            yield lambda: log.read_text().splitlines()


def refused(org="my-scratch"):
    """Ask for a new password; return what the helper raised, or None."""
    try:
        scratch_password.set_password_once_more(org)
    except scratch_password.PasswordNotSet as exc:
        return exc
    return None


def test_the_helper_runs_the_task_once_per_browser_step():
    with browser_step() as calls:
        harness.check("the first time it runs the task", refused() is None)
        harness.equal("for the org that the caller named, from the repository",
                      calls(), [f"{REPO}|task run {TASK} --org my-scratch"])
        error = refused()
        harness.check("the second time it stops and names the task", TASK in str(error) and "still" in str(error))
        harness.equal("without running it again", len(calls()), 1)


def test_the_helper_stops_when_its_caller_named_no_scratch_org():
    left_over = {"RLM_" + "SCRATCH_ORG": "left-over"}  # it was read from here once
    for org in (None, ""):
        with browser_step(**left_over) as calls:
            error = refused(org)
            harness.check(f"it says so and names the task ({org!r})",
                          "not started for a scratch org" in str(error) and TASK in str(error))
            harness.equal(f"and runs nothing, whatever the environment names ({org!r})", calls(), [])


def test_the_helper_says_why_the_task_did_not_help():
    with browser_step(fails=True):
        error = refused()
        harness.check("a failed task is named", TASK in str(error) and "failed" in str(error))
        harness.equal("with the last thing it said", error.detail, "Error: refused here")
    with browser_step(cci=False):
        harness.check("cci is not there", "cci" in str(refused()) and TASK in str(refused()))


def test_only_a_scratch_org_is_named_to_a_browser_step():
    orgs = {f"scratch={scratch}": types.SimpleNamespace(name="my-org", scratch=scratch) for scratch in (False, None)}
    orgs["no such field"] = types.SimpleNamespace(username="u", name="my-org")
    orgs["no name"] = types.SimpleNamespace(username="u", scratch=True)
    scratch = types.SimpleNamespace(name="my-org", scratch=True)
    harness.equal("a scratch org is named to Playwright", robot_utils.scratch_org_name(scratch), "my-org")
    harness.equal("and to Robot", robot_utils.scratch_org_arguments(scratch), ["--variable", "SCRATCH_ORG:my-org"])
    for what, org in orgs.items():
        harness.equal(f"nothing is named ({what})",
                      (robot_utils.scratch_org_name(org), robot_utils.scratch_org_arguments(org)),
                      (None, ["--variable", "SCRATCH_ORG:"]))


def test_the_page_is_known_by_its_title():
    for title, is_it in {"Change Your Password | Salesforce": True, "change your password": True,
                         "Setup Home": False, "": False}.items():
        harness.equal(f"title {title!r}", scratch_password.is_password_page(title), is_it)


# ── nobody types a password ──────────────────────────────────────────────────────────────────────

_TYPING = {
    ".robot": [
        (re.compile(r"\bInput\s+Password\b", re.IGNORECASE), "types a password"),
        (re.compile(r"\bInput\s+Text\b.*passw", re.IGNORECASE), "types into a password field"),
        (re.compile(r"type\W{1,3}password", re.IGNORECASE), "looks for a password field"),
        (re.compile(r"^\s*\$\{[^}]*passw[^}]*\}\s*=?\s+(?!\$)\S", re.IGNORECASE), "gives a password variable a value"),
    ],
    ".py": [
        (re.compile(r"type\W{1,3}password", re.IGNORECASE), "looks for a password field"),
        (re.compile(r"\.(fill|type|press_sequentially|send_keys|insert_text)\("), "types into the page"),
    ],
}


def typing_problems(name, source):
    return [f"{name}:{number}: {rule}" for number, line in enumerate(source.splitlines(), 1)
            for pattern, rule in _TYPING[Path(name).suffix] if pattern.search(line)]


def test_no_setup_step_types_a_password():
    files = [path for folder in ("robot", "scripts/setup_ui", "tasks") for path in sorted((REPO / folder).rglob("*"))
             if path.suffix in _TYPING and "results" not in path.parts]
    harness.check("it reads the Robot resource and the Playwright module",
                  {"SetupToggles.robot", "setup_page.py"} <= {path.name for path in files})
    check("the setup steps", [problem for path in files for problem in
                              typing_problems(str(path.relative_to(REPO)), path.read_text(encoding="utf-8"))])


def test_the_typing_check_fails_for_each_way_to_break_it():
    broken = {
        "x.robot": [f"${{SCRATCH_NEW_PASSWORD}}    {MARKER}", "    Input Password    ${el}    ${x}",
                    f"    Input Text    id:newpassword    {MARKER}", '    Get WebElements    css:input[type="password"]'],
        "x.py": [f"page.locator('#p').fill('{MARKER}')", "page.locator('input[type=password]')"],
    }
    for name, lines in broken.items():
        for number, line in enumerate(lines, 1):
            found = typing_problems(name, f"\n{line}\n")
            harness.check(f"found: {name} example {number}, on its line", found and found[0].startswith(f"{name}:2: "))
            harness.check(f"and its message does not show the line: {name} example {number}", MARKER not in " ".join(found))


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
