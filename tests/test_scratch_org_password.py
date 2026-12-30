#!/usr/bin/env python3
"""The build gives each scratch org a random password that nothing logs, returns, keeps or types.

    python tests/test_scratch_org_password.py

No org. A failure names a file, a line and a rule, and never shows what is on that line: a line that
breaks a rule here can hold a password, and the output of this suite reaches the public log of a
workflow. So nothing here compares or prints file content; ``check`` gets a yes or no and such names.
"""
import contextlib
import io
import logging
import re
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from tasks import rlm_set_scratch_org_password as module  # noqa: E402  (before cumulusci: see that module)

import yaml  # noqa: E402
from cumulusci.core.config import TaskConfig  # noqa: E402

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


def run_task(org, options=None):
    """Run the task as CumulusCI does. Returns (error or None, what it logged)."""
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

    error = None
    try:
        Task(project, TaskConfig({"options": options or {}}), org)()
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


def test_the_task_takes_no_options():
    harness.check("the command line offers none", module.SetScratchOrgPassword.task_options == {})
    for name in ("apex", "param1", "path"):  # each could carry a value into the request or a log
        org = FakeOrg()
        error, logs = run_task(org, {name: MARKER})
        harness.check(f"{name} is refused by name", name in str(error))
        harness.check(f"{name}: nothing was sent", org.sent == [])
        harness.check(f"{name}: its value is not shown", MARKER not in f"{error}{logs}")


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


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
