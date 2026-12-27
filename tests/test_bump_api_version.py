#!/usr/bin/env python3
"""Offline tests for scripts/ai/bump_api_version.py.

Provenance lines (a capture recorded at a past release) must survive a bump, and they
are protected by what the line says, never by its position. A per-line (path, number)
exclusion table used to exist; it drifted the moment a line was inserted above its
target and then shielded an unrelated live pin. These tests keep that class closed:

  * no position-keyed exclusion table exists;
  * the two lines that table used to protect are still spared by PROVENANCE_LINE_RE;
  * a dry run to the next version never changes a provenance or floor line (the repo-wide
    `--check` is the always-run `api_version_pins` gate check, not repeated here).

Usage: python tests/test_bump_api_version.py
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "ai" / "bump_api_version.py"

spec = importlib.util.spec_from_file_location("bump_api_version", SCRIPT)
bump = importlib.util.module_from_spec(spec)
sys.modules["bump_api_version"] = bump
spec.loader.exec_module(bump)

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("bump api version")
check = harness.check


# The current target, read from the project's own source of truth rather than restated here.
CURRENT = re.search(r'^\s*api_version:\s*"([0-9]{2}\.0)"', (ROOT / "cumulusci.yml").read_text(encoding="utf-8"), re.M).group(1)

# The formerly position-keyed lines, found by content so this test cannot drift either.
FORMER = {
    "scripts/context_service/examples/contextServiceLifecycle.apex": "dataPath semantics",
    "unpackaged/post_build_support/classes/RLM_DecisionTableManagerController.cls": "bindingobjectformula (",
}

# Lines that state a floor ("only as of vNN") and would become false if retargeted, found by
# content. Wordings of that shape that no provenance form covers ("baseline", "introduced in",
# "pinned to", "at least") must not sit on a line the bump rewrites: none do today, and the
# dry-run check below fails if one appears.
FLOOR_FILES = {
    "unpackaged/post_mcp_custom/classes/RLM_CloneSalesTransaction.cls": ["ASYNC-CAPABLE", "exist only"],
    "unpackaged/post_mcp_custom/classes/RLM_CloneSalesTransactionTest.cls": ["async-capable ("],
}
# Matched case-insensitively against each line the dry run would rewrite. "since" counts only
# before a version, so a causal "since" beside a live pin does not trip it. Any rewritten line
# naming MIN_API_VERSION trips it on purpose: only the assignment is spared, and a line that
# names the constant beside a version needs a human look.
UNGUARDED_WORDINGS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"baseline", r"introduced in", r"pinned to", r"at least", r"floor", r"only from",
    r"minimum", r"\bsince v?[0-9]{2}\.0", r"gone in", r"min_api_version"))

print("position-keyed exclusions")
check("EXCLUDED_LINES table is gone", not hasattr(bump, "EXCLUDED_LINES"))
check("validate_excluded_lines is gone", not hasattr(bump, "validate_excluded_lines"))

print("former exclusions and floor lines are protected by content")
for rel, needle in FORMER.items():
    lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
    hits = [ln for ln in lines if needle in ln and re.search(r"v?[0-9]{2}\.0", ln)]
    check(f"{rel}: version-bearing provenance line exists", len(hits) == 1, f"found {len(hits)}")
    for ln in hits:
        check(f"{rel}: spared by PROVENANCE_LINE_RE", bool(bump.PROVENANCE_LINE_RE.search(ln)), ln.strip())

print("rule and provenance self-tests")
check("provenance grammar intact", bump.validate_provenance_grammar() == [])
check("every rule matches its probe",
      bump.validate_rules(bump.build_rules(), CURRENT) == [])

print("provenance regex is word-bounded")
for text in ("alias offset v68.0", "it has offered v68.0", "unobserved at v68.0",
             "unverified on v68.0", "xlive-verified v68.0",
             "foo(MIN_API_VERSION, 'v68.0')", "see MIN_API_VERSION for v68.0",
             'if MIN_API_VERSION == "v68.0":', 'log("MIN_API_VERSION: %s", v); api = "v68.0"',
             '# MIN_API_VERSION: see above; pin = "v68.0"', 'msg = "MIN_API_VERSION: unset, api = v68.0"',
             '# MIN_API_VERSION: default api = "v68.0"', 'x = MIN_API_VERSION = "v68.0"',
             'api = "v68.0"  # MIN_API_VERSION = 65 is the floor',
             "apiVersion = '68.0'; // MIN_API_VERSION = 65 is the floor",
             'log("x; MIN_API_VERSION = %s", v); api = "v68.0"'):
    check(f"does not spare a live pin on {text!r}", not bump.PROVENANCE_LINE_RE.search(text))
_slow = "MIN_API_VERSION: " + "|".join(["a[]"] * 60)
try:
    # A subprocess, because a regex in this process cannot be interrupted if it backtracks.
    _r = subprocess.run(
        [sys.executable, "-I", "-c",
         "import re,sys; re.compile(sys.argv[1], int(sys.argv[2])).search(sys.argv[3])",
         bump.PROVENANCE_LINE_RE.pattern, str(int(bump.PROVENANCE_LINE_RE.flags)), _slow],
        capture_output=True, timeout=5)
    _ok, _why = _r.returncode == 0, "probe exited non-zero"
except subprocess.TimeoutExpired:
    _ok, _why = False, "catastrophic backtracking: the 60-segment probe did not finish in 5s"
check("no catastrophic backtracking on a 60-segment annotation", _ok, _why)
for text in ("# MIN_API_VERSION = v67.0 \u2014 some note", "// MIN_API_VERSION = 65", "as of v67.0", "as-of v67.0", "observed at v67.0", "MIN_API_VERSION = \"65.0\"",
             'MIN_API_VERSION: str = "65.0"', "MIN_API_VERSION:str=\"65.0\"",
             'MIN_API_VERSION: Final[str] = "65.0"', 'MIN_API_VERSION: str | None = "65.0"',
             'MIN_API_VERSION: "str" = "65.0"', 'MIN_API_VERSION: Final[Literal["65.0"]] = "65.0"',
             '    MIN_API_VERSION = "65.0"', 'x = 1; MIN_API_VERSION = "65.0"',
             "live-verified v67.0", "verified on 262 / v67.0"):
    check(f"spares {text!r}", bool(bump.PROVENANCE_LINE_RE.search(text)))

print("unguarded-wording check reads 'since' only before a version")
since = next(w for w in UNGUARDED_WORDINGS if "since" in w.pattern)
check("'since v67.0' is an unguarded floor wording", bool(since.search("supported since v67.0")))
check("causal 'since' beside a pin is not", not since.search('apiVersion "68.0" // since the gateway needs it'))

print("floor lines exist and are spared by content")
for rel, needles in FLOOR_FILES.items():
    lines = (ROOT / rel).read_text(encoding="utf-8").splitlines()
    for needle in needles:
        hits = [ln for ln in lines if needle in ln and re.search(r"v?[0-9]{2}\.0", ln)]
        check(f"{rel}: {needle!r} line carries a version", bool(hits))
        check(f"{rel}: {needle!r} line spared by PROVENANCE_LINE_RE",
              all(bump.PROVENANCE_LINE_RE.search(ln) for ln in hits), str(hits))

# End to end: a dry run to the next version writes nothing and lists every line it WOULD change.
# Position-independence cannot be shown on one line's text, but it can be shown here: whatever
# the line numbers are today, no changed line may be a provenance or floor statement.
print("dry run to the next version spares provenance and floor lines")
target = bump.next_version(CURRENT)
before = subprocess.run(["git", "diff", "--no-ext-diff"], cwd=ROOT, capture_output=True, text=True).stdout
r = subprocess.run([sys.executable, str(SCRIPT), "--to", target, "--verbose"], cwd=ROOT,
                   capture_output=True, text=True)
check("dry run exits 0", r.returncode == 0, (r.stdout[-300:] + r.stderr[-300:]))
changed: list[tuple[str, str]] = []  # (path, old line)
path = ""
for raw in r.stdout.splitlines():
    m = re.match(r"^    (\S+):\d+$", raw)
    if m:
        path = m.group(1)
    elif raw.startswith("      - "):
        changed.append((path, raw[8:]))
check("dry run found live pins to rewrite", len(changed) > 100, str(len(changed)))
# NOTE: the first assertion below only proves process() still honours PROVENANCE_LINE_RE; it is
# not coverage of the phrase list. Coverage of wordings the list lacks is the second assertion.
forms = [f.lower() for f in bump.PROVENANCE_FORMS]
leaked = [(p, ln.strip()[:80]) for p, ln in changed if any(f in ln.lower() for f in forms)]
check("no changed line carries a provenance phrase (process() guard)", not leaked, str(leaked[:3]))
unguarded = [(p, ln.strip()[:80]) for p, ln in changed
             if any(w.search(ln) for w in UNGUARDED_WORDINGS)]
check("no changed line uses a floor wording the grammar does not guard", not unguarded,
      str(unguarded[:3]))
marked = list(FORMER.values()) + [n for needles in FLOOR_FILES.values() for n in needles]
rewritten = [(p, ln.strip()[:80]) for p, ln in changed if any(n in ln for n in marked)]
check("no former-exclusion or floor line is rewritten", not rewritten, str(rewritten[:3]))
skill_scripts = {p for p in bump.tracked_files() if re.match(r"skills/[^/]+/scripts/.*\.py$", p)}
check("the skills hold Python scripts", len(skill_scripts) > 20, str(len(skill_scripts)))
for rule in bump.build_rules():
    if rule.name in ("python", "python-service-path"):
        check(f"rule {rule.name} reads every Python script of the skills", skill_scripts <= set(rule.files()),
              str(sorted(skill_scripts - set(rule.files()))[:3]))
CLIENT = "skills/expression-sets/scripts/expression_sets/_client.py"
check("the pin of the expression set toolkit is rewritten",
      [ln.strip() for p, ln in changed if p == CLIENT] == [f'DEFAULT_API_VERSION = "{CURRENT}"'], CLIENT)
after = subprocess.run(["git", "diff", "--no-ext-diff"], cwd=ROOT, capture_output=True, text=True).stdout
check("dry run wrote nothing", before == after)

sys.exit(harness.finish())
