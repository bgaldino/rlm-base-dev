"""
cumulusci.yml `when:` guard lint: every flow step's `when:` expression across the project.

Checked offline, against the repository's own cumulusci.yml:
- presence and type of `when:`;
- flow-step placement, with the KNOWN_FLOW_GUARDS allowlist (issue #333);
- rejection of brackets and `)(`;
- rejection of dotted runs of more than two segments;
- the `project_config` / `org_config` namespace, with ALLOWED_ORG_CONFIG_REFS;
- unknown flags, with KNOWN_UNDECLARED (issue #331);
- constant folding and parent/child implication.

Moved out of the suite that is now tests/cci_tasks/test_decision_table_tasks.py (todo 568, from
085/086). It walks every flow and every flag, which has nothing to do with decision tables.
Expressions are evaluated in CumulusCI's
own Jinja2 engine when it is importable, with an eval fallback otherwise.

    python tests/metadata/test_cumulusci_when_guards.py
"""
import os
import re
import sys
from pathlib import Path

import yaml

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402

REPO = Path(__file__).resolve().parent.parent.parent

# Four checks, each over every flow, so the count does not depend on the data.
harness = Harness("cumulusci.yml when: guard lint", expected=4)
check = harness.check

with open(REPO / "cumulusci.yml") as fh:
    cci = yaml.safe_load(fh)
declared_flags = set(cci["project"]["custom"])

try:
    from jinja2.sandbox import ImmutableSandboxedEnvironment
    _jinja_env = ImmutableSandboxedEnvironment()
except ImportError:  # jinja2 ships with CumulusCI; absent in the bare offline environment
    _jinja_env = None

print("cumulusci.yml when: guards")

# ⚠ The one thing Jinja2 swallows silently is a flag name that does not exist: it is
# Undefined, therefore falsy, therefore the step never runs — and nothing errors. That is
# bit-for-bit the bug this branch exists to fix, so a typo in any `when:` would reintroduce
# it invisibly. Checked by name against the real flag list, which needs no engine at all.
#
# ⚠ Match the WHOLE reference, not just `project__custom__<name>`. A malformed PREFIX —
# `project__custom_rating`, one underscore short — produces no match for the narrow pattern,
# so an unknown-flag scan finds nothing to complain about and the typo sails through as a
# falsy Undefined. Extracting every `<namespace>.<attribute>` and requiring project_config
# attributes to be exactly `project__custom__<declared flag>` closes that hole.
#
# ⚠ Scanned across EVERY flow, not just refresh_all_decision_tables (where it started). The marginal cost is one extra loop and
# widening it is what found the psg_debug defect below on the first run.
# ⚠ Validate the COMPLETE org_config reference, not just the namespace. Allowlisting
# `org_config` wholesale lets `org_config.scrtch` through — and CCI's OrgConfig resolves an
# unknown attribute to None rather than raising, so under Jinja2 that typo is falsy and the
# guarded step is silently skipped. That is bit-for-bit the defect class this check exists to
# catch, just in the other namespace. Verified live 2026-07-27: `org_config.scrtch` -> None.
# CumulusCI puts exactly two names in the when: context (flowrunner.py:511-513), and these are
# the only org_config attributes the repo uses; a static set needs no CumulusCI import, so the
# offline suite stays offline.
ALLOWED_ORG_CONFIG_REFS = {"org_config.scratch", "org_config.org_type"}

# ⚠ EMPTY, and it must stay empty. `psg_debug` used to gate two steps of
# assign_feature_permission_sets (tso->pcm, billing->blng) and was never declared in
# project.custom, so both evaluated `<flag> and Undefined` -> False in every org and had never
# run. Those two dead steps and their two now-orphaned permission-set anchors
# (rlm_pcm_ps_api_names, rlm_blng_ps_api_names) were DELETED — pack 082, issue #331 — so no
# undeclared reference remains. A new entry here is a new defect, not documentation: fix the
# offending `when:` instead.
#
# ⚠ The check is scoped to (flow, step, flag), NOT the bare name: an entry forgives only that
# one site, so a genuinely new undeclared reference at any other step still fails. There is no
# longer any legitimate undeclared reference, so keep this empty rather than re-adding a tuple.
# ⚠ EMPTY, and it must stay empty. CCI discards a `when:` on a `flow:` step (see the check
# below), so such a guard reads as load-bearing while doing nothing. The seven that existed
# were removed rather than kept as documentation — issue #333. Every child step already
# re-guarded on the same flag (4/4, 3/3, 10/10, 2/2, 3/3, 6/6, 7/7), so the removal changed
# no build behaviour; it only made the file say what CCI actually does.
#
# Re-populating this set is not the way to land a new misplaced guard. Guard the child steps.
#
# ⚠ Keyed to the CHILD FLOW, not just the coordinate, and checked for EQUALITY below, so an
# entry cannot rot silently. A bare positional tuple rots four ways and only ONE is loud:
#
#   guard removed from the step   -> silent
#   step deleted                  -> silent
#   `flow:` becomes `task:`       -> silent
#   step renumbered               -> LOUD
#
# Each silent path would leave a stale tuple that then forgives whatever nested-flow step later
# occupies that slot. Measured as two edits, each individually correct: fix site 29 properly,
# then land a NEW misplaced guard there — 87/87, exit 0. Binding the child name also stops a
# swapped child from inheriting the exemption (measured: swapping in another flow passed).
KNOWN_FLOW_GUARDS = {}

KNOWN_UNDECLARED = set()

# ⚠ Consume the WHOLE dotted run. `re.findall(r"(\w+)\.(\w+)", ...)` matches non-overlapping,
# so `org_config.scratch.nonexistent` yields only ("org_config", "scratch") — an ALLOWED
# reference — and the trailing segment is never examined. Jinja2 resolves that third hop to a
# falsy Undefined and the guarded step is silently skipped, so the check passes while the name
# it claims to validate does not resolve. Measured by both reviewers in round 6: zero failures.
# A chain rooted at an UNKNOWN namespace was always caught; the hole was chains rooted at a
# name the check recognises. Anything beyond <namespace>.<attribute> is now rejected outright.
# ⚠ Dot notation is not the only way to reach a name, and the forms the scan cannot parse are
# the ones that vanish from validation entirely. `project_config["project__custom__ts0"]`,
# `org_config["scrtch"]` and a bare `commmerce` produce ZERO matches for the dotted-run pattern,
# so bad_refs stays empty while Jinja2 resolves each to a falsy undefined and silently skips the
# step. Verified live 2026-07-27: all three evaluate to None. Same false-negative class as the
# 3-deep chain, not the known safe-direction string/float false positive.
#
# So: fail closed on ANY identifier the dotted-run scan did not consume. Spans are tracked rather
# than names, because a bare `tso` alongside a valid `...project__custom__tso` would otherwise be
# excused by sharing a segment name.
STRING_LITERAL = re.compile(r"'[^']*'|\"[^\"]*\"")
# ⚠ Scan for UNMODELLED TOKENS rather than modelling identifiers. Two rounds were spent chasing
# Jinja's identifier alphabet — `[A-Za-z_]\w*` missed `коммерция`, and `[^\W\d]\w*` still missed
# U+2118 ℘ and U+212E ℮, which Jinja accepts as identifier starts and Python's `\w` does not.
# Each measured at 87/87, exit 0, while CCI's own Jinja resolved them to falsy None.
#
# Approximating someone else's grammar is a losing game, and jinja2 cannot be imported here
# anyway (absent in the bare offline environment). So invert it: split on the characters this
# scan DOES model — whitespace, operators, grouping — and treat every remaining run as
# unmodelled unless it is a reserved word or a bare number. Anything the scan cannot account
# for fails closed by construction, whatever alphabet it is written in.
UNMODELLED_TOKEN = re.compile(r"[^\s()\[\],!=<>+\-*/%|&~.]+")
JINJA_RESERVED = {"and", "or", "not", "in", "is", "if", "else", "true", "false", "none"}

bad_refs = {}
seen_undeclared = set()
seen_flow_guards = {}
clean_exprs = []
for flow_name, flow in (cci.get("flows") or {}).items():
    for key, step in ((flow or {}).get("steps") or {}).items():
        # ⚠ Validate the RAW value BEFORE normalising emptiness. Writing
        # `.get("when") or ""` first maps every FALSY non-string to "" and the next line skips
        # it, so the type guard below was unreachable for exactly the value that matters.
        # Measured: `when: false` in a real flow step produced 87/87, exit 0.
        #
        # ⚠ And `when: false` is not a harmless spelling. CumulusCI's runner tests
        # `if step.when:` before compiling (flowrunner.py) — so a bool False is treated as
        # NO GUARD AT ALL and the step runs unconditionally, which is the exact opposite of
        # what someone writing `when: false` intends. That makes it a live repo defect, not a
        # scanner inconvenience, so it is flagged rather than skipped.
        # ⚠ Key on PRESENCE, not truthiness. Round 10 hoisted the type guard above the emptiness
        # check so falsy non-strings could not vanish — but it exempted None and the next line
        # still swallowed every falsy string, so `when: ''` and a null `when:` both gave 87/87
        # and exit 0. The null case is the likely one: PyYAML maps a commented-out expression
        # body to None while leaving the key present, which is exactly how someone disables a
        # guard while debugging.
        #
        #     when: # project_config.project__custom__rating   ->  {'when': None}
        #
        # It reads as "this step is off". It means "this step now runs in EVERY org", because
        # CCI's runner tests `if step.when:` before compiling — a falsy value is not a disabled
        # guard, it is no guard at all. Same production consequence as `when: false`.
        # A whitespace-only value is folded in: it is truthy, so Jinja raises loudly rather than
        # skipping silently, but it is the same unmodelled-value class and there is no reason to
        # leave one leg standing.
        if "when" not in (step or {}):
            continue

        # ⚠ CCI DISCARDS a `when:` on a nested-flow step. `FlowCoordinator._visit_step` copies
        # `when=step_config.get("when")` into the StepSpec inside its `if "task"` branch ONLY;
        # the `if "flow"` branch recursively expands the child steps and never reads the parent
        # guard. Verified in the installed CumulusCI source. So the guard is silently dropped and
        # the child flow runs unconditionally — a guarded step that is not guarded, which is this
        # suite's whole subject.
        if "flow" in step:
            if KNOWN_FLOW_GUARDS.get((flow_name, key)) == step["flow"]:
                # ⚠ Exempt from the PLACEMENT rule only. Deliberately no `continue`: an
                # allowlisted site still falls through to the type, blank, reference and token
                # checks, so a bogus flag or a null value at one of these slots is still caught.
                seen_flow_guards[(flow_name, key)] = step["flow"]
            else:
                bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                    f"when: on a `flow:` step (-> {step['flow']!r}). CCI reads `when` only for "
                    "`task:` steps, so this guard is DISCARDED and the child flow runs "
                    "unconditionally. Guard the child steps instead."
                )
                continue
        raw_expr = step["when"]
        if not isinstance(raw_expr, str) or not raw_expr.strip():
            bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                f"{raw_expr!r} (empty, null or non-string when:. CCI evaluates `if step.when:` "
                "before compiling, so a falsy value runs this step UNGUARDED rather than gating "
                "it; a whitespace-only value raises TemplateSyntaxError at flow time)"
            )
            continue
        # Blank out string literals so a quoted comparand ("Developer Edition") is not read as
        # an unresolved name. Substituting spaces keeps every other offset intact.
        expr = STRING_LITERAL.sub(lambda m: " " * len(m.group(0)), raw_expr)

        # ⚠ A guard that references no flag is not a guard. Round 12 rejected a `when:` that was
        # exactly one reserved word; add a second token and it fell through, because every token
        # was reserved or numeric so the scan below found nothing unconsumed. Measured against
        # CCI's own Jinja environment — each of these passed the suite at 87/87, exit 0:
        #
        #     not true       -> False     false or false -> False     1 == 2  -> False
        #     none or none   -> None      (none)         -> None      '"off"' -> 'off'
        #
        # `not true` is the realistic one: it is a recognisable way to disable a step by hand
        # while debugging, and it reads as "this step is off". Under flowrunner it is a non-empty
        # STRING, so it passes `if step.when:`, compiles, and evaluates false — the step is
        # SILENTLY SKIPPED. That is the failure this whole branch exists to prevent, and it is a
        # different mechanism from round 11's `when: false`, which is a YAML bool caught by the
        # type guard above.
        #
        # This subsumes the bare-keyword check it replaces, so JINJA_RESERVED now has exactly one
        # reading again. It is stricter than any alphabet rule rather than another approximation
        # of one: an expression naming neither namespace cannot be a flag guard, whatever it is
        # spelled with. Verified against all 198 live clauses — every one names a namespace.
        if not re.search(r"\b(?:project_config|org_config)\b", expr):
            bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                f"{raw_expr!r} references no flag — every token is a Jinja constant or operator, "
                "so this folds to a fixed value and the step is either always skipped or always "
                "run. A when: that names neither project_config nor org_config is not a guard."
            )
            continue

        # ⚠ Reject SUBSCRIPTS OUTRIGHT, and a call applied to a grouped expression. The previous
        # rule looked only at the character immediately after each dotted match, so a closing
        # delimiter hid the suffix: `(org_config.scratch)["bogus"]` and `[org_config.scratch][1]`
        # both passed 86/86 with exit 0. That was the FOURTH variant of one false negative in
        # four rounds — 3-deep chains, bracket-rooted names, bracket-suffixed references, and now
        # grouped ones — each fix making the next look covered.
        #
        # So stop closing variants and close the class: NO `when:` in this repo uses a bracket at
        # all (measured across every `when:` clause), so any bracket is an unmodelled form and fails
        # closed. A legitimate `x in ['a','b']` would be rejected too — that is the same trade as
        # JINJA_RESERVED and ALLOWED_ORG_CONFIG_REFS, and the message names the remedy.
        if "[" in expr or "]" in expr:
            bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                f"{raw_expr!r} contains a subscript. This scan does not model bracket access, and "
                "a subscript that does not resolve is falsy under Jinja2 — the step would be "
                "skipped silently. Rewrite as <namespace>.<attribute>, or extend this scan."
            )
            continue
        if re.search(r"[\)\]]\s*\(", expr):
            bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                f"{raw_expr!r} calls a grouped expression; this scan does not model it"
            )
            continue

        consumed_spans = []
        for match in re.finditer(r"\b\w+(?:\.\w+)+", expr):
            consumed_spans.append(match.span())
            run = match.group(0)
            segments = run.split(".")
            if len(segments) > 2:
                bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                    f"{run} (chained past <namespace>.<attribute>; the tail resolves to Undefined)"
                )
                continue
            # ⚠ Reject a SUBSCRIPT OR CALL after an otherwise-valid reference. The dotted-run
            # scan consumes `org_config.scratch` and the unconsumed-identifier pass sees nothing
            # left, because the quoted key was blanked and an integer index has no identifier at
            # all — so `org_config.scratch["bogus"]` and `org_config.scratch[0]` were reported
            # clean. Measured: the whole suite passed 86/86 on the first form. Jinja2 resolves
            # each to a falsy undefined and silently skips the step, which is the same
            # false-negative class as the 3-deep chain and the bracket-rooted forms before it.
            tail = expr[match.end():].lstrip()
            if tail[:1] in ("[", "("):
                bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                    f"{run}{tail[:1]} (subscript or call after a reference; the suffix "
                    "resolves to Undefined and this scan does not model it)"
                )
                continue
            namespace, attribute = segments
            if namespace == "org_config":
                if run in ALLOWED_ORG_CONFIG_REFS:
                    continue
            # ⚠ Namespace must be exactly project_config. Matching on the attribute alone also
            # accepted `other.project__custom__rating`, which fails loudly at runtime but should
            # not pass a check whose whole job is catching names that will not resolve.
            elif namespace == "project_config" and attribute.startswith("project__custom__"):
                flag = attribute[len("project__custom__"):]
                if flag in declared_flags:
                    continue
                if (flow_name, key, flag) in KNOWN_UNDECLARED:
                    seen_undeclared.add((flow_name, key, flag))
                    continue
            bad_refs.setdefault(f"{flow_name}[{key}]", []).append(run)

        # Anything the dotted-run scan did not consume: a bare name in any alphabet, a filter,
        # a callee, a stray token. Blank the consumed spans first so a leftover is genuinely
        # leftover, then fail closed on whatever remains.
        scrubbed = list(expr)
        for start, end in consumed_spans:
            scrubbed[start:end] = " " * (end - start)
        for match in UNMODELLED_TOKEN.finditer("".join(scrubbed)):
            token = match.group(0)
            # ⚠ EXACT spelling, and ASCII digits only. `.lower()` exempted `NONE`, `AND`, `Not`
            # and friends, which Jinja does NOT accept as keywords — it resolves them as
            # undefined names, i.e. falsy, i.e. the guarded step is silently skipped. Measured at
            # 87/87, exit 0. `str.isdigit()` is Unicode-wide and exempted `٣`, `²`, `①`, `３`,
            # none of which are valid Jinja numerals; that direction is loud (TemplateSyntaxError)
            # rather than silent, but it is the same alphabet approximation this scan abandoned.
            if token in JINJA_RESERVED or (token.isascii() and token.isdigit()):
                continue
            bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
                f"{token} in {raw_expr!r}: not consumed as <namespace>.<attribute> — a bare "
                "name, a subscript, or a Jinja filter/test this scan does not model. If it is a "
                "filter, add it to JINJA_RESERVED; if it is a name, fix it."
            )

        if not bad_refs.get(f"{flow_name}[{key}]"):
            clean_exprs.append((flow_name, key, raw_expr, expr))

# ⚠ A guard whose value cannot VARY is not a guard. Round 13 required the expression to NAME a
# namespace, which is syntactic; what is defended is semantic — does the input change the answer.
#
#     <flag> and false          <flag> and not <flag>          <flag> == "yes"
#     not <flag> or true        org_type == "X" and false      scratch and not scratch
#
# All fold to a constant, so the step always runs or is always skipped. `<flag> and false` is the
# plausible authoring path: it disables a step while leaving the original guard visible to
# restore, which is LESS work than deleting the line.
#
# ⚠ This pass FAILS CLOSED. Its first version skipped anything it could not analyse — an
# unsupported shape, too many variables, or any evaluation error — and every skip was silent.
# Measured on the CumulusCI-less interpreter the module docstring tells you to use, five
# constant-folding forms including `<flag> and false` passed at 89/89, exit 0: Python has no
# `true`/`false`/`none`, so `eval` raised NameError and the bare `except` swallowed it. The skip
# was not the edge case, it was the COMMON case. Anything unanalysable is now reported.
#
# ⚠ Evaluate raw_expr, not the string-blanked `expr`. Blanking turns `<flag> == "yes"` into a
# syntax error, which the old `except` then swallowed — so a bool compared to a string, which is
# constant False, went unchecked.
#
# ⚠ Enumerate real domains, not booleans-for-everything. project.custom holds 81 strings and 40
# lists as well as 41 bools, and org_type is string-valued — forcing those to True/False both
# invents false positives and misses real constants. Each reference gets the values it can
# actually take: bools -> {False, True}; anything else -> its declared value plus a sentinel that
# equals nothing; org_type -> the literals compared against in the expression, plus a sentinel.
#
# ⚠ Enumerate COMBINATIONS, not the two uniform assignments. `a and not b` is a real guard,
# invariant under all-False and all-True, varying only at (a=True, b=False).
import itertools

CUSTOM_VALUES = cci["project"]["custom"]
_SENTINEL = object()


_LITERAL = re.compile(r"'([^']*)'|\"([^\"]*)\"")

# ⚠ Assignments enumerated per expression. A BOUND, not a truncation — exceeding it raises, and
# the caller REPORTS it. Set to 2**8 so it AGREES with the 8-variable cap enforced below rather
# than contradicting it: eight bool flags is exactly 256, so every clause the variable cap admits
# is enumerable, and only genuinely wide string domains breach this one. Two bounds that disagree
# means the stricter one silently owns the limit while the looser one documents a lie. Largest
# live enumeration today is 32 (prepare_billing[3], five flags).
ENUM_CAP = 256


def _literals_in(expr):
    return [a or b for a, b in _LITERAL.findall(expr)]


def _flag_domain(name, expr=""):
    """
    The values a flag can actually take, as far as this expression can distinguish them.

    ⚠ A domain must be the VALUE SPACE, not a token standing in for it. The previous
    `[declared_value, object()]` was neither, and it failed in BOTH directions — measured
    round 16, on both interpreters:

      FALSE POSITIVE — `<flag> == "acme"` on a flag declared `'qb'` was reported as a constant,
      because "acme" was never in the domain. That is precisely how you gate a step on a
      NON-default value, so the pass rejected the guard for the crime of not being the default,
      and pushed the author toward the shapes it could not check. Same for a bare string or
      list flag (no falsy member) and for any numeric comparison (`TypeError` against a bare
      `object()`, reported as though the GUARD were malformed).

      FALSE NEGATIVE — `_implies` reuses this domain, so a child guard `== "qb" or == "acme"`
      under parent `== "qb"` passed 89/89 while firing at `product_dataset='acme'`, where the
      parent does not. A child running in exactly the org the discarded parent guard excluded
      is the precise safety basis the whole allowlist rests on. That is the dangerous
      direction, and it is the same defect class round 15's check was added to close — one
      type along. "Has a guard" was too weak; "implies over an incomplete domain" is too weak
      in the same way.

    Harvesting the literals the expression actually compares against, plus a falsy stand-in of
    the declared type, closes both at once.
    """
    value = CUSTOM_VALUES.get(name)
    if isinstance(value, bool):
        return [False, True]
    # ⚠ None carries None ITSELF, not just the bools it might later become. An absent key and a
    # key declared null are indistinguishable to CCI — BaseConfig.lookup() returns None for
    # both — so `<flag> is none` is a real guard that varies. Enumerated over {False, True}
    # alone it produced one verdict and was reported as always skipped.
    if value is None:
        return [None, False, True]
    falsy = "" if isinstance(value, str) else ([] if isinstance(value, list) else 0)
    domain, seen = [], set()
    for candidate in [value, falsy, *_literals_in(expr)]:
        if repr(candidate) not in seen:
            seen.add(repr(candidate))
            domain.append(candidate)
    return domain


def _org_type_domain(expr):
    # ⚠ NO silent truncation. The `[:3]` slice this replaces let a four-literal implication
    # violation through at 89/89 on BOTH interpreters — parent `!= "D"`, children
    # `in ("A","B","C","D")`, and "D" was simply never evaluated, so the counterexample was
    # discarded before it could be found. A domain that quietly drops a value is the same
    # failure as a check that quietly skips, which is what round 15 was spent removing. The
    # size bound now lives in _enumerate, where breaching it RAISES and gets reported.
    return list(dict.fromkeys(_literals_in(expr))) + [_SENTINEL]


def _enumerate(domains, scratches, org_types):
    """Assignment count, or raise. Bounded loudly rather than trimmed silently."""
    size = len(scratches) * len(org_types)
    for domain in domains:
        size *= len(domain)
    if size > ENUM_CAP:
        raise ValueError(f"{size} assignments to enumerate — beyond the cap of {ENUM_CAP}")
    return size


def _evaluate(expr, flag_values, scratch, org_type):
    """Evaluate one assignment. Raises on anything this harness cannot model."""
    # ⚠ Reject Jinja's `~` on BOTH engines, so the two agree. It is a SyntaxError to `eval` and
    # there is no overload path (Python's `~` is unary), so it cannot be modelled without a
    # parser — and expression string-surgery is the thing three separate findings have been
    # about. Left unhandled it produced the one measured divergence in this pass: `<flag> ~ ""
    # == "qb"` passed under jinja2 and was reported without it. That direction is SAFE, and it
    # is still wrong: a suite whose verdict depends on which interpreter ran it cannot be used
    # to compare interpreters, which is the whole basis of running it under both. Rejecting
    # uniformly costs a guard shape no live clause uses (0 of 198) and buys agreement.
    if "~" in expr:
        raise ValueError(
            "uses Jinja's `~` concatenation, which this harness models on neither engine — "
            "rewrite the comparison without it, or compare the flag directly"
        )
    custom = type("_P", (), {})()
    for flag in declared_flags:
        setattr(custom, f"project__custom__{flag}", CUSTOM_VALUES.get(flag))
    for flag, value in flag_values.items():
        setattr(custom, f"project__custom__{flag}", value)
    org = type("_O", (), {"scratch": scratch, "org_type": org_type})()
    if _jinja_env is not None:
        return bool(_jinja_env.compile_expression(expr)(project_config=custom, org_config=org))
    # ⚠ Supply Jinja's constants. Python has none of them, so without this the fallback raises
    # NameError on the exact expressions this pass exists to catch.
    return bool(eval(expr, {"__builtins__": {}},
                     {"project_config": custom, "org_config": org,
                      "true": True, "false": False, "none": None}))


def _verdicts(expr):
    """Every verdict this expression can produce. Raises if it cannot be enumerated."""
    flags = sorted(set(re.findall(r"project__custom__(\w+)", expr)))
    uses_scratch = bool(re.search(r"\borg_config\.scratch\b", expr))
    uses_org_type = bool(re.search(r"\borg_config\.org_type\b", expr))
    if not (flags or uses_scratch or uses_org_type):
        raise ValueError("references nothing enumerable")
    if len(flags) + uses_scratch + uses_org_type > 8:
        raise ValueError(f"{len(flags) + uses_scratch + uses_org_type} variables — beyond the cap")
    domains = [_flag_domain(f, expr) for f in flags]
    scratches = [False, True] if uses_scratch else [None]
    org_types = _org_type_domain(expr) if uses_org_type else [None]
    _enumerate(domains, scratches, org_types)
    # ⚠ No `if domains else` second branch. `itertools.product(*[])` yields exactly `[()]` and
    # `dict(zip([], ()))` is `{}`, so this comprehension already produces the single empty
    # assignment the removed branch produced — verified by execution. It was a duplicated
    # _evaluate call site that could drift from this one.
    return {
        _evaluate(expr, dict(zip(flags, combo)), scratch, org_type)
        for combo in itertools.product(*domains)
        for scratch in scratches
        for org_type in org_types
    }


for flow_name, key, raw_expr, expr in clean_exprs:
    try:
        verdicts = _verdicts(raw_expr)
    except Exception as exc:
        bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
            f"{raw_expr!r} could not be checked for invariance ({type(exc).__name__}: {exc}). "
            "Reported rather than skipped: a guard this harness cannot evaluate is a guard "
            "nothing is checking, and silent skips are how constant guards got through before."
        )
        continue
    if len(verdicts) == 1:
        always = "always runs" if verdicts.pop() else "is always skipped"
        bad_refs.setdefault(f"{flow_name}[{key}]", []).append(
            f"{raw_expr!r} names a reference but its value cannot vary — every combination of "
            f"the inputs it references gives the same answer, so the step {always}. That is a "
            "constant wearing a guard's clothes."
        )

check(
    f"every when: across all {len(cci.get('flows') or {})} flows resolves to a real name",
    not bad_refs,
    f"bad references: {bad_refs} — if one is a legitimate new org_config attribute, "
    "add the complete reference to ALLOWED_ORG_CONFIG_REFS",
)

# ⚠ EQUALITY, not disjointness. The exemption set has to track the live references in both
# directions, and there are more than two ways for it to rot: issue #331 closed by DECLARING
# the flag, closed by DELETING both steps, or the steps RELOCATED. Each leaves a stale tuple
# that silently forgives whatever later occupies that flow/step slot. A disjointness check
# saw only the first. Measured: deleting the two dead references broke zero checks.
# ⚠ EQUALITY, for the same reason as KNOWN_UNDECLARED below — and this set did not inherit it
# when it was added a round later. Three of its four rot paths are silent, and a stale tuple then
# forgives a genuinely NEW misplaced guard at that slot.
check(
    "KNOWN_FLOW_GUARDS matches the live misplaced guards exactly — no stale or missing entry",
    seen_flow_guards == KNOWN_FLOW_GUARDS,
    f"stale, delete these: {sorted(set(KNOWN_FLOW_GUARDS) - set(seen_flow_guards))}; "
    f"unlisted or child changed: {sorted(set(seen_flow_guards.items()) - set(KNOWN_FLOW_GUARDS.items()))}",
)

# ⚠ Enforce the CONTRACT that makes an exemption safe, not just its coordinate. A misplaced
# guard is only forgivable when every child step re-guards on the same flag — that was the
# entire argument for issue #333 being latent rather than live, and it is what any future
# entry would have to earn. Vacuous today because the set is empty; kept so that re-adding an
# entry cannot skip the check. Measured while the set was populated: deleting all four `when:`
# clauses from prepare_collections gave 87/87, exit 0, at which point CCI discards the
# allowlisted parent guard and runs four tasks unconditionally.
# ⚠ The child must IMPLY the parent, not merely carry some guard. "Has a when:" was too weak:
# replacing all four prepare_collections child guards with an unrelated flag passed 89/89, and so
# did widening one to `collections or rating`. In both cases rating=true, collections=false runs
# child work the discarded parent guard was meant to suppress — which contradicts the exact
# safety basis the allowlist rests on. Implication is decidable with the same enumeration the
# invariance pass uses: for every assignment where the child fires, the parent must fire too.
def _implies(child_expr, parent_expr):
    combined = f"({child_expr}) and ({parent_expr})"
    flags = sorted(set(re.findall(r"project__custom__(\w+)", combined)))
    uses_scratch = bool(re.search(r"\borg_config\.scratch\b", combined))
    uses_org_type = bool(re.search(r"\borg_config\.org_type\b", combined))
    if len(flags) + uses_scratch + uses_org_type > 8:
        raise ValueError("beyond the enumeration cap")
    # ⚠ Pass `combined`, so the literals BOTH sides compare against are in the domain. Without
    # it the child's own comparands were invisible here, and a child firing at a value the
    # parent excludes returned True — the round-16 false negative.
    domains = [_flag_domain(f, combined) for f in flags] or [[None]]
    scratches = [False, True] if uses_scratch else [None]
    org_types = _org_type_domain(combined) if uses_org_type else [None]
    _enumerate(domains, scratches, org_types)
    for combo in itertools.product(*domains):
        values = dict(zip(flags, combo)) if flags else {}
        for scratch in scratches:
            for org_type in org_types:
                if _evaluate(child_expr, values, scratch, org_type) and not _evaluate(
                    parent_expr, values, scratch, org_type
                ):
                    return False
    return True


unguarded_children = {}
for (parent, step_key), child_flow in KNOWN_FLOW_GUARDS.items():
    site = f"{parent}[{step_key}] -> {child_flow}"
    parent_when = (((cci.get("flows") or {}).get(parent) or {}).get("steps") or {}).get(step_key, {})
    parent_when = parent_when.get("when") if isinstance(parent_when, dict) else None
    kids = ((cci.get("flows") or {}).get(child_flow) or {}).get("steps") or {}
    if not kids or not isinstance(parent_when, str):
        unguarded_children[site] = "no steps" if not kids else "parent when: is missing or not a string"
        continue
    problems = []
    for k, st in kids.items():
        child_when = st.get("when") if isinstance(st, dict) else None
        if not isinstance(child_when, str) or not child_when.strip():
            problems.append(f"step {k}: no guard")
            continue
        try:
            if not _implies(child_when, parent_when):
                problems.append(f"step {k}: {child_when!r} does not imply the parent guard")
        except Exception as exc:
            problems.append(f"step {k}: guard not checkable ({type(exc).__name__}: {exc})")
    if problems:
        unguarded_children[site] = problems
check(
    "every allowlisted flow guard is backed by children whose guards imply it",
    not unguarded_children,
    f"these children could run when the discarded parent guard says they should not: "
    f"{unguarded_children}",
)

check(
    "KNOWN_UNDECLARED matches the live exemptions exactly — no stale or missing entry",
    seen_undeclared == KNOWN_UNDECLARED,
    f"stale, delete these: {sorted(KNOWN_UNDECLARED - seen_undeclared)}; "
    f"unlisted: {sorted(seen_undeclared - KNOWN_UNDECLARED)}",
)

# A bare finish(), not sys.exit(finish()): a check added below this line then still runs and is
# reported as CHECKS AFTER THE SUMMARY (exit 1). The harness's exit hook turns a failed status
# into exit 1.
harness.finish()
