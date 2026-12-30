#!/usr/bin/env python3
"""The build gives each scratch org a random password that nothing logs, returns, keeps or types.

    python tests/test_scratch_org_password.py

No org. A failure names a file, a line and a rule, and never shows what is on that line: a line that
breaks a rule here can hold a password, and the output of this suite reaches the public log of a
workflow. So nothing here compares or prints file content; ``check`` gets a yes or no and such names.
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from _harness import Harness  # noqa: E402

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


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
