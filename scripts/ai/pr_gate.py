#!/usr/bin/env python3
"""Run the mechanical checks a change actually needs, and report the status of every one.

Nothing mechanical ran on a pull request here unless it touched agent tooling: the only
`pull_request` workflow was path-filtered to `AGENTS.md`, `.cursor/**`, `.agents/**` and
`scripts/ai/**`. A PR changing `tasks/`, `tests/`, `datasets/`, `templates/`,
`force-app/`, `unpackaged/`, `robot/` or `cumulusci.yml` got **no** automated check —
not the offline suites, not the dataset validators, not the doc-step or ERD-count gates.
Every one of those was enforced only by an agent reading a checklist, which is the
enforcement that failed in #264-27, #264-55 and #264-56: all three found by hand, late.

**Why a driver instead of `paths:` filters and `if:` conditions in the workflow.** The two
fail in *opposite* directions, and this was documented backwards until a review caught it. A
workflow skipped by path filtering never reports at all: a check required on it stays
**Pending**, and a PR needing it is blocked from merging forever — so a `paths:` filter would
wedge every PR that happens not to touch the paths. A job or step skipped by an `if:`
condition is the reverse: it reports **success**, so it reads exactly like a pass. Selection
therefore happens here, in one job that always runs, with every check reported under an
explicit status. A check that did not run says so on its own line.

Four statuses that are easy to conflate and must not be:

* `SKIPPED` — not selected, because nothing the check covers changed. Benign, but printed.
* `MISSING-DEP` — selected, but its interpreter or a package is absent. **This fails the
  gate.** Treating it as a skip is how a broken install silently turns a gate green; the
  same absence hole that let a documentation check pass by finding nothing to check.
* `ADVISORY-DEP` — the same absence on an advisory check, which does *not* fail the gate.
  A separate label because the two differ only in consequence, and reading one as the
  other is the mistake this list exists to prevent.
* `ADVISORY` — runs, reports, and never fails the gate. No check currently uses it.
  `validate_sfdmu_v5_datasets.py` was the one exception, exiting non-zero on a clean tree:
  two Criticals that were the validator's own false positives (pack 123 fixed them — a
  `Readonly` object owes no source CSV; a per-pass CSV lives under `objectset_source/`), plus
  High findings standing — zero-byte `Upsert` CSVs under `datasets/sfdmu/mfg/en-US/mfg-multicurrency/`
  — real but dormant, because that plan was unwired. *Either* bucket failed the validator, so
  fixing only the Criticals could not turn it gating; pack 110 removed the plan too, and the
  check now gates like every other. The status stays defined for the next check that earns it:
  a check that always fails gets ignored, and an ignored check is worse than an absent one, so
  it gets labelled with the reason instead.

Exit codes follow `check_branch_scope.py`, so a tool error is never read as a verdict:
0 = every selected gating check passed · 1 = at least one failed · 2 = usage or tool error.

Usage:
    python scripts/ai/pr_gate.py --base origin/main        # select from the diff vs a ref
    python scripts/ai/pr_gate.py --changed-files-from f   # one path per line (tests, CI)
    python scripts/ai/pr_gate.py --all                    # ignore selection, run everything
    python scripts/ai/pr_gate.py --list                   # print the matrix, run nothing
    python scripts/ai/pr_gate.py --requirements --base X  # extra pip deps the selection needs
    python scripts/ai/pr_gate.py --needs-node --base X    # whether CI must `npm ci` (true/false)

Run as a script, the gate re-runs itself under the gate interpreter (the main checkout's
`.venv`, resolved by `gate_python.py`) when this interpreter lacks a selected check's
dependency and that one has them all. On a workstation `python` is the pyenv Python, which
`.envrc` selects and which never had the gate's packages, so a bare `python
scripts/ai/pr_gate.py` would otherwise report MISSING-DEP for a setup reason. CI installs
the selection's requirements into its own interpreter, so nothing is missing there and
nothing re-runs. With no usable gate interpreter the run continues here, and MISSING-DEP
reports what's absent. `gate_python.py` reads `$RLM_GATE_PYTHON` to name the gate
interpreter, an environment read this file inherits by importing it. tests/test_pr_gate.py
pins that import to `reexec_under_gate_interpreter`, so the variable can choose the
interpreter on that missing-dependency path and nowhere else.
"""

import argparse
import difflib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Package -> the import that proves it is USABLE, not merely present. `cumulusci` maps to
# `cumulusci.core.tasks` because the top-level package can import on an install that cannot
# run a task. (CumulusCI 4.8.1 reached `fs` -> `pkg_resources` there, which a Python 3.12+ venv
# lacks without setuptools; 4.10.1 no longer depends on `fs`, and setuptools 82+ no longer
# ships `pkg_resources` at all.) Probed with a real
# import rather than `find_spec`, which answers "is there a file to import" and so calls such
# an install fine — the failure then surfaces as two unrelated-looking suite failures instead
# of one blocked dependency. `analyze_agent_tooling.py` also needs Python 3.10+
# (`sys.stdlib_module_names`); on 3.9 it reported `json, os, re` as non-stdlib, so the version
# is checked as a dependency rather than assumed.
DEPS = {
    "PyYAML": "yaml",
    "cumulusci": "cumulusci.core.tasks",
    "pytest": "pytest",
    "textual": "textual",
    "requests": "requests",
    "robotframework": "robot",
    "robotframework-seleniumlibrary": "SeleniumLibrary",
}

# What `--requirements` emits, so CI installs only what the selection needs. CumulusCI is
# pinned to the version `prepare-rlm-org.yml` installs: two workflows resolving different
# CumulusCI versions would let a flow-citation check pass here and fail there.
PINS = {"cumulusci": "cumulusci==4.11.0", "robotframework": "robotframework>=7.5.1,<8",
        "robotframework-seleniumlibrary": "robotframework-seleniumlibrary>=6.9.0,<7"}

# Installed alongside a package. CumulusCI 4.8.1 needed setuptools for `fs` -> `pkg_resources`;
# 4.10.1 dropped `fs`, so this is now only the same `setuptools>=75.4` floor that
# `prepare-rlm-org.yml`, the Docker image and `update-toolchain.sh` install (snowfakery expects
# a modern setuptools). It is uncapped: a fresh CumulusCI 4.11.0 venv imports and runs `cci`
# with setuptools 84, which has no `pkg_resources`. Emitting it here keeps the installs in step.
CO_REQUIRES = {"cumulusci": ["setuptools>=75.4"]}

# Install stages: `--requirements --stage N` prints only stage N, and CI runs one `pip install`
# per stage, in order. CumulusCI 4.11.0 declares `robotframework-seleniumlibrary<6` and
# `selenium<4`, while the Robot suites need seleniumlibrary>=6.9.0,<7 and selenium>=4.55
# (robot/requirements.txt), so one `pip install` of both is ResolutionImpossible. Production
# resolves it the same way this does: `prepare-rlm-org.yml` installs cumulusci, then
# `-r robot/requirements.txt` in a second call, and docker/Dockerfile injects the Robot stack into
# the CumulusCI pipx venv afterwards, accepting pip's post-install conflict warning. Staging
# makes the gate test the environment those build. A package absent from STAGE is stage 1; plain
# `--requirements` (no `--stage`) prints every stage in order.
STAGE = {"robotframework": 2, "robotframework-seleniumlibrary": 2}
STAGE_COUNT = max(STAGE.values(), default=1)

# Lines of an advisory check's output to keep — the FIRST lines, not the last: the SFDMU
# validator puts its summary and its Critical counts at the top and then lists every passing
# plan, so tailing kept a wall of passes and elided the only thing the reader needs.
# Gating failures are never truncated.
ADVISORY_HEAD = 20

# Per-check wall-clock ceiling. Generous: the slowest real check is ~8s.
CHECK_TIMEOUT = 900

# A fixture whose git command reaches this repository instead of its throwaway one (an inherited
# GIT_DIR from a git hook, or a cwd that isn't a repository yet) writes to the developer's .git/config,
# and the change outlives the run. An early test_branch_scope.py fixture wrote `user.name test` and
# `user.email t@example.com` there, and every commit for two months carried them (todo 237). A leak
# can also stage files into this repo's index or commit onto its branch, which no after-the-fact
# guard can undo. So there are two layers: `run()` starts every check without git's
# repository-locating variables (`check_env()`), so a fixture cannot inherit a path to this repo; and
# it still fails a check that leaves the config changed, for the leaks the environment cannot cause
# (a fixture whose cwd is not a repository yet walks up into this one). Suites keep their own
# preamble too, because they are also run directly, outside the gate.
#
# Every variable here either names a repository, work tree, index or object store, or can rewrite
# this repository's own config: the legacy GIT_CONFIG names the file `git config` writes, and
# GIT_CONFIG_PARAMETERS/COUNT/KEY_n/VALUE_n inject settings such as `core.bare` or `core.worktree`.
# The same list the git-using suites drop in their preambles. Deliberately kept:
# GIT_CEILING_DIRECTORIES only narrows discovery, and a check starts at the repository root, so it
# cannot aim a check at this repo but can stop a fixture walking up into it; and
# GIT_CONFIG_GLOBAL/SYSTEM/NOSYSTEM name the user's and system's config, not this repository's, and
# are how a hermetic caller keeps ~/.gitconfig (a global hooksPath, gpgsign) out of fixtures.
GIT_LOCATING_ENV = frozenset((
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX", "GIT_NAMESPACE",
    "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
))
GIT_CONFIG_INJECTION_PREFIXES = ("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")


def check_env():
    """This process's environment minus git's repository-locating variables, for a check to run in."""
    return {k: v for k, v in os.environ.items()
            if k not in GIT_LOCATING_ENV and not k.startswith(GIT_CONFIG_INJECTION_PREFIXES)}


def repo_config_paths():
    """The config files this repository's git commands can write: the shared config (.git/config, or
    for a linked worktree, whose .git is a file naming its gitdir, the main repository's, found
    through `commondir`) and this worktree's own config.worktree, which `extensions.worktreeConfig`
    makes live. File reads only. Empty when there's no repository to read."""
    dot_git = os.path.join(REPO_ROOT, ".git")
    if os.path.isdir(dot_git):
        return [os.path.join(dot_git, "config"), os.path.join(dot_git, "config.worktree")]
    try:
        with open(dot_git, encoding="utf-8") as fh:
            line = fh.readline().strip()
        if not line.startswith("gitdir:"):
            return []
        gitdir = os.path.normpath(os.path.join(REPO_ROOT, line[len("gitdir:"):].strip()))
        common = gitdir
        if os.path.isfile(os.path.join(gitdir, "commondir")):
            with open(os.path.join(gitdir, "commondir"), encoding="utf-8") as fh:
                common = os.path.normpath(os.path.join(gitdir, fh.read().strip()))
        return [os.path.join(common, "config"), os.path.join(gitdir, "config.worktree")]
    except OSError:
        return []


def repo_config_bytes():
    """{path: bytes} for repo_config_paths(), None for one that doesn't exist (so creating it counts as
    a change)."""
    out = {}
    for path in repo_config_paths():
        try:
            with open(path, "rb") as fh:
                out[path] = fh.read()
        except OSError:
            out[path] = None
    return out


# The shared config is also written by every *other* worktree of this repository: another session's
# `git push -u`, or a branch it creates from a remote-tracking ref, adds a `[branch "<name>"]` section
# mid-run, and that failed an innocent check twice during PR 702. Who wrote a change cannot be known
# from here (PR 705 tried to infer it from refs, then from worktrees, and a leaked fixture command met
# each test in one step), so the guard judges what the change leaves behind. A file's change passes, as
# a printed note, only when it is confined to branches that each meet all of these:
# - refs/heads/<name> exists;
# - every entry that changed is a bookkeeping key (BOOKKEEPING_KEYS);
# - afterwards, every `remote` the branch has is a remote the same file defines (has a url for), and
#   every `merge` is refs/heads/<name> itself, as `push -u` and `switch -c X origin/X` write them; a
#   branch left with a remote but no merge fails when that remote has a non-glob fetch refspec, since
#   `git pull` then merges the first refspec's fixed branch. A file holding an include or includeIf excuses nothing, since an include inserts its
#   entries where it stands and moving a branch's lines across it changes which value wins.
# The last point is judged on the branch's state after the change, not on the entries that changed: a
# `merge` naming another branch, left from before or added now, makes `git pull` merge it and
# `git push` under push.default=upstream push there (`feat -> trunk`), and a URL or `.` as `remote`
# sends a bare push somewhere no remote names. So those fail, as do `rebase`, `pushRemote`,
# `mergeOptions`, user.*, core.*, remote.* and the rest, and any entry changed alongside them.
# Accepted: a swap between two remotes the file defines, since tracking steers only a bare `git push`
# or `git pull` and this repository's docs push with an explicit remote and branch; and bytes git reads
# as no entry (a comment) beside an excused branch, since git reads them as nothing (alone, they fail).
# A section removed for a branch that no longer exists fails, by the owner's decision (pinned).
#
# Both snapshots are read by git itself (`git config --file - --no-includes --null --list`, the
# snapshot on stdin), not by a parser here: a hand-rolled one disagreed with git repeatedly in PR
# 705's reviews (a backslash continuation, a section opened on a header's own line, splitlines()
# breaking on \f and U+2028), each time letting a line git reads as user.* pass as a branch's. That
# reads the snapshot alone: no `-c`, no GIT_CONFIG_* variables, and includes listed as plain
# `include.path` entries rather than followed. A snapshot git cannot read excuses nothing.

# What `push -u` writes (remote, merge), plus notes this repository's shared config already carries
# from editors: VS Code's and Cursor's `vscode-merge-base`, and the GitHub Pull Requests extension's
# `github-pr-owner-number` and `github-pr-base-branch`. None of the notes changes what git does.
BOOKKEEPING_KEYS = {"remote", "merge", "vscode-merge-base", "github-pr-owner-number",
                    "github-pr-base-branch"}

# Notes about excused `[branch]` bookkeeping, collected by run() and printed by main() whatever the
# check's verdict: a passing check's output is otherwise never shown.
CONFIG_NOTES = []


def config_entries(data):
    """git's own reading of one config snapshot, as [(key, value)] in file order: the key with its
    section and variable lowercased and its subsection verbatim, the value None for a bare boolean.
    [] for a missing or empty file; None when git cannot read it."""
    if not data:
        return []
    out = git(["config", "--file", "-", "--no-includes", "--null", "--list"],
              "config --list of a snapshot", fatal=False, stdin=data)
    if out is None:
        return None
    entries = []
    for record in out.split("\0")[:-1]:
        key, newline, value = record.partition("\n")
        entries.append((key, value if newline else None))
    return entries


def branch_of(key):
    """X for a `branch.X.<variable>` key, else None (`branch.autosetupmerge` has no subsection). X is
    everything between the first dot and the last: a variable name holds no dot, a branch name may."""
    if not key.startswith("branch."):
        return None
    name, dot, _ = key[len("branch."):].rpartition(".")
    return name if dot else None


def without(entries, branches):
    """`entries` less every `branch.X.*` entry whose X is in `branches`, order kept."""
    return [entry for entry in entries if branch_of(entry[0]) not in branches]


def shown(text):
    """`text` (decoded with surrogateescape) made printable: each undecodable byte as `\\xNN`, so two
    non-UTF-8 values stay distinct on screen and print() cannot raise on a lone surrogate, and a
    carriage return as `\\r`, so a terminal cannot overwrite the line it ends."""
    return (text.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")
            .replace("\r", "\\r"))


def local_branches():
    """Every `refs/heads/` name in this repository, short form: what a `[branch]` subsection names.
    Split on "\\n" only: a ref name cannot hold a control character, but it can hold U+2028, which
    splitlines() would cut into a fabricated shorter ref (Copilot, PR 705). Decoded exactly as
    config_entries() decodes git's reading of the config, so the two compare like for like. None
    when the refs cannot be listed, which excuses nothing rather than stopping the gate and losing
    the diff of what changed."""
    out = git(["for-each-ref", "--format=%(refname)", "refs/heads/"], "for-each-ref refs/heads/",
              fatal=False)
    if out is None:
        return None
    return {ref[len("refs/heads/"):] for ref in out.split("\n") if ref.startswith("refs/heads/")}


def excused_branches(old, new, real):
    """The branches whose entries moved between `old` and `new` and meet the rule above: real
    (in `real`), changed only in bookkeeping keys, and left tracking only themselves on a defined
    remote."""
    # An include inserts its entries where it stands, so moving a branch's lines across one changes
    # which value wins without changing the branch's own entries: a file with one excuses nothing.
    if any(key == "include.path" or key.startswith("includeif.") for key, _ in old + new):
        return set()
    groups = [{}, {}]
    for group, entries in zip(groups, (old, new)):
        for entry in entries:
            group.setdefault(branch_of(entry[0]), []).append(entry)
    # A remote's name may hold dots, so it is everything between `remote.` and `.url`.
    remotes = {key[len("remote."):-len(".url")] for key, _ in new
               if key.startswith("remote.") and key.endswith(".url")}
    fetches = {}
    for key, value in new:
        if key.startswith("remote.") and key.endswith(".fetch"):
            fetches.setdefault(key[len("remote."):-len(".fetch")], []).append(value or "")
    excused = set()
    for name in (set(groups[0]) | set(groups[1])) & real:
        was, now = groups[0].get(name, []), groups[1].get(name, [])
        if was == now:
            continue
        # Everything but bookkeeping must be identical, in order: git uses a repeated key's last value,
        # so reordering two `rebase` or `pushRemote` lines changes what git does.
        if ([entry for entry in was if entry[0].rpartition(".")[2] not in BOOKKEEPING_KEYS]
                == [entry for entry in now if entry[0].rpartition(".")[2] not in BOOKKEEPING_KEYS]
                and all(value in remotes for key, value in now if key.endswith(".remote"))
                # With no merge, `git pull` merges the remote's first refspec: a fixed branch unless
                # every refspec is a glob.
                and (any(key.endswith(".merge") for key, _ in now)
                     or all("*" in spec for key, value in now if key.endswith(".remote")
                            for spec in fetches.get(value, ())))
                and all(value == f"refs/heads/{name}" for key, value in now if key.endswith(".merge"))):
            excused.add(name)
    return excused


def config_change_note(before, after):
    """(note, fails) for the repository config files' change during a check: ("", False) when none
    changed. A file whose change is confined to excusable `[branch]` bookkeeping (see the comment
    above BOOKKEEPING_KEYS) is noted, not failed. Any other change fails, with the diff of every
    changed file and the excused branches named."""
    changed = [path for path in before if after.get(path) != before[path]]
    if not changed:
        return "", False
    real = local_branches()
    excused, failing, unread = set(), [], real is None
    real = real or set()
    for path in changed:
        old, new = config_entries(before[path]), config_entries(after.get(path))
        unread |= old is None or new is None
        ours = excused_branches(old, new, real) if old is not None and new is not None else set()
        # A file passes only when its excused branches account for every entry that changed.
        if not ours or without(old, ours) != without(new, ours):
            failing.append(path)
        excused |= ours
    named = ", ".join(shown(name) for name in sorted(excused))
    if not failing:
        return ("\nnote: the repository's git config changed [branch] bookkeeping for " + named
                + " while this check ran: a real local branch's tracking of its own name on a remote"
                " this config defines (which steers only a bare `git push` or `git pull`), or an"
                " editor's note. Left in place.\n", False)
    diffs = []
    for path in changed:
        name = os.path.basename(path)
        text = [shown((data or b"").decode("utf-8", "surrogateescape"))
                for data in (before[path], after.get(path))]
        diffs += difflib.unified_diff(text[0].split("\n"), text[1].split("\n"),
                                      f"{name} before", f"{name} after", lineterm="")
    return ("\nThe repository's git config (" + ", ".join(os.path.basename(p) for p in failing) + ")"
            " changed while this check ran. A fixture git command may have reached the real"
            " repository (or something else wrote it meanwhile). Only [branch] bookkeeping is excused"
            " (a real local branch's tracking of its own name on a defined remote, or an editor's"
            " note), and this change is not that"
            + (": git could not read a snapshot of it or list the local branches, so nothing could be"
               " excused" if unread else "")
            + ". Restore it by hand; the change is not reverted for you."
            + (f" (The [branch] bookkeeping for {named} in the diff below is excused.)" if excused
               else "") + "\n" + "\n".join(diffs) + "\n", True)


# name, command, path prefixes that select it, extra pip deps, gating, note.
# `suffixes` is for a check that reads the whole repo rather than a subtree: prefixes cannot
# express "every .md file", and pretending otherwise is how a check ends up unable to select
# on the very files it audits.
CHECKS = [
    dict(
        name="agent_tooling",
        cmd=["python", "scripts/ai/analyze_agent_tooling.py", "check"],
        # Navigation targets can live anywhere (including images and extensionless
        # files). Always select this cheap check so target-only removals cannot bypass it.
        triggers=["scripts/ai/analyze_agent_tooling.py"], always=True,
        deps=[], min_python=(3, 10), gating=True,
    ),
    dict(
        name="release_refs",
        cmd=["python", "scripts/ai/check_release_refs.py"],
        # Branches are named by role, never by release number (README → Branch
        # Information). It reads every tracked text file, so like agent_tooling it always
        # runs rather than mirroring a scope here: ~2,900 files in about three seconds (it is profiled: keep it there).
        triggers=["scripts/ai/check_release_refs.py"], always=True,
        deps=[], gating=True,
    ),
    dict(
        name="private_refs",
        cmd=["python", "scripts/ai/check_private_refs.py"],
        # Citations into the private `.agents/artifacts/` tree must be tier-shaped and, where the
        # clone is present, resolve (todo 358). One `git grep` finds the citing files, so it always
        # runs, in under a second. Keeping the tree untracked is the dockerignore check's job.
        triggers=["scripts/ai/check_private_refs.py"], always=True,
        deps=[], gating=True,
    ),
    dict(
        name="mirror_safety",
        cmd=["python", "scripts/ai/check_mirror_safety.py"],
        # Every tracked file is published to a public mirror, so none may cite an internal source
        # (core paths and branches, Java classes and lines, GUS ids, gate names, chat links,
        # internal tool names; skill-authoring -> Source tags). A leak can arrive in any text
        # file, so like private_refs it always runs; one pass over the tracked text takes
        # about 16 seconds. The tree is clean, so a finding is always the change's own.
        triggers=["scripts/ai/check_mirror_safety.py"], always=True,
        deps=[], gating=True,
        # Without the private denylist the check passes on the structural rules alone and says so
        # on stderr; a passing check's output is dropped, so this line is surfaced as a notice.
        pass_notice="private denylist not loaded",
    ),
    dict(
        name="rule_quotes",
        cmd=["python", "scripts/ai/check_rule_quotes.py"],
        # A Cursor rule quotes lines of a skill page or AGENTS.md, so an edit to either side can
        # part them. Those two are the only sources the script accepts.
        triggers=["scripts/ai/check_rule_quotes.py", ".cursor/rules/", "skills/", "AGENTS.md"],
        deps=[], gating=True,
    ),
    dict(
        name="do_not_rules",
        cmd=["python", "scripts/ai/check_do_not_rules.py"],
        # AGENTS.md's DO NOT items 2-7, checked as states of the tree (todo 532): no force-app
        # profile layout or app grants, no force-app actionOverrides, no unapproved Insert +
        # deleteOldData, no access token as a target org, no EmailTemplatePage template, no real
        # network email. Item 5 reads every .py and .sh file, so like private_refs it always runs
        # (under a second).
        triggers=["scripts/ai/check_do_not_rules.py"], always=True,
        deps=[], gating=True,
    ),
    dict(
        name="helper_imports",
        cmd=["python", "scripts/ai/check_helper_imports.py"],
        # The modules directly under scripts/ are imported by plain name, never as
        # `scripts.<name>`: one process that loads both forms holds two copies, and an `except`
        # misses the other copy's error. Any .py file can bring the package form back, so like
        # private_refs it always runs; parsing every one takes about three seconds.
        triggers=["scripts/ai/check_helper_imports.py"], always=True,
        deps=[], gating=True,
    ),
    dict(
        name="skill_copies",
        cmd=["python", "scripts/ai/sync_skill_copies.py", "--check"],
        # A skill's scripts import copies in their own _shared/ folder, written from the modules under
        # scripts/ and from the files on its list. A source, a copy or a skill script's imports can put them out of step.
        # Triggers are prefixes, so scripts/ also selects it for files below that it does not read.
        # tests/test_pr_gate.py fails when a listed file is outside them.
        triggers=["scripts/", "skills/", "docs/erds/"],
        # sys.stdlib_module_names needs 3.10.
        deps=[], min_python=(3, 10), gating=True,
    ),
    dict(
        name="script_contract",
        cmd=["python", "scripts/ai/check_script_contract.py"],
        # The scripts inside skill folders keep the contract in skill-authoring's structure.md. It reads
        # them, each skill's SKILL.md and, for the org that a person has to name, every .py under scripts/.
        triggers=["scripts/", "skills/"],
        deps=[], gating=True,
    ),
    dict(
        name="post_ux_generated",
        cmd=["python", "scripts/ai/check_do_not_rules.py", "--post-ux"],
        # AGENTS.md DO NOT item 1 (todo 532): unpackaged/post_ux/ must equal a fresh assembly of
        # templates/ by scripts/ux/ux_tool.py, which reads cumulusci.yml's flag defaults (PyYAML).
        # Selected by everything that assembly reads or that it is compared against.
        triggers=["scripts/ai/check_do_not_rules.py", "templates/", "unpackaged/post_ux/",
                  "scripts/ux/", "cumulusci.yml"],
        deps=["PyYAML"], gating=True,
    ),
    dict(
        name="skill_staleness",
        cmd=["python", "scripts/ai/check_skill_staleness.py"],
        # Stale release pins, links into an older docs/salesforce/<n>/ snapshot that the active
        # one also carries, and Help ids missing from the snapshots. It reads the skills against
        # the snapshots and the manifest's active release, so any of the three selects it.
        triggers=["scripts/ai/check_skill_staleness.py", "skills/",
                  "docs/salesforce/", ".claude/skill-manifest.yml"],
        deps=[], gating=True,
    ),
    dict(
        name="docs_entry_paths",
        cmd=["python", "scripts/ai/check_docs_entry_paths.py"],
        # Three things the docs sweep settled (todo 598): every guide directly under docs/guides/
        # is linked from docs/index.md, the retired name of the hosted MCP product stays in the
        # file that describes its retirement, and a `git clone` command stays in the pages that
        # own cloning. The name can arrive in any tracked text file, so like private_refs it
        # always runs (about a second over the tracked tree).
        triggers=["scripts/ai/check_docs_entry_paths.py"], always=True,
        deps=[], gating=True,
    ),
    dict(
        name="skill_packaging",
        cmd=["python", "scripts/ai/check_skill_packaging.py"],
        # The plugin manifests (Claude Code, Codex) and skills.sh.json must agree on name and
        # set no version, declare nothing a plugin install would activate (hooks, MCP servers,
        # agents, commands), the skill tree in skills/ must have no symlinks or gaps,
        # and none of the other paths a plugin install discovers by itself may exist at the
        # repository root. So the manifests, the tree and every one of those root paths select
        # it. So do a `.pyc` and a file in a `__pycache__` folder, wherever they are, which it
        # refuses when git tracks them, and the zip builder, whose rules it applies.
        # The root paths mirror AUTO_DISCOVERED in check_skill_packaging.py (this module does
        # not import the checker; tests/test_pr_gate.py fails when the two lists drift). Triggers
        # match by prefix: `commands/` is the root folder only (not `.claude/commands/`,
        # `scripts/bin/`, `docs/SKILL.md`), and `exact` catches a bare file where a folder is
        # expected.
        triggers=["scripts/ai/check_skill_packaging.py", "scripts/ai/build_skills_zip.py",
                  ".claude-plugin/plugin.json",
                  ".claude-plugin/marketplace.json", ".codex-plugin/plugin.json",
                  "skills.sh.json", "skills/",
                  "commands/", "agents/", "hooks/hooks.json", ".mcp.json",
                  ".lsp.json", "output-styles/", "workflows/", "themes/",
                  "monitors/monitors.json", "bin/", "SKILL.md"],
        exact=["skills", "commands", "agents", "output-styles", "workflows", "themes", "bin"],
        suffixes=[".pyc"], segments=["__pycache__"],
        deps=[], gating=True,
    ),
    dict(
        name="skill_size",
        # A size never fails the gate: the script exits 0, and its one WARN line, which names
        # the over-long bodies, is surfaced as a notice.
        cmd=["python", "scripts/ai/check_skill_size.py"],
        triggers=["scripts/ai/check_skill_size.py", "skills/"],
        deps=[], gating=True, pass_notice="WARN ",
    ),
    dict(
        name="skill_coverage",
        # What a skill edit dropped. Like skill_size it is a notice: without --strict a lost name exits
        # 0 with a WARN line, and with --notice so does an unknown base or a crash of the comparison.
        # The gate itself makes no exception: a script that cannot start, or a timeout, still fails.
        # It compares two trees, so resolve() adds the gate's own --base.
        cmd=["python", "scripts/ai/check_skill_coverage.py"],
        triggers=["scripts/ai/check_skill_coverage.py", "skills/"],
        deps=[], gating=True, pass_notice="WARN ",
    ),
    dict(
        name="doc_snapshot_footers",
        cmd=["python", "scripts/doc_snapshot/check.py", "--active"],
        # Every captured article of the active release must end with the source-attribution
        # footer (retained atlas articles once lacked it). The release comes from
        # salesforce_release_active in the manifest, so a missing manifest or key fails the
        # check rather than skipping it. Triggers are the whole snapshot tree (not one release's
        # path, which would go stale at the next release), the tool, and the manifest.
        triggers=["docs/salesforce/", "scripts/doc_snapshot/", ".claude/skill-manifest.yml"],
        deps=[], gating=True,
    ),
    dict(
        name="permission_set_dependencies",
        cmd=["python", "scripts/ai/check_permission_set_dependencies.py"],
        # A missing label, or read or view all on an object without the same on an object it
        # depends on (Entitlement without Account, for example), can fail the deploy; the script
        # holds the pairs. It reads every tracked permission set, so it selects on the suffix
        # rather than a subtree.
        triggers=["scripts/ai/check_permission_set_dependencies.py"],
        suffixes=[".permissionset-meta.xml"],
        deps=[], gating=True,
    ),
    dict(
        name="skill_manifest",
        cmd=["python", "scripts/ai/skill_manifest.py", "--check"],
        # The audit resolves every path the manifest cites, and the manifest cites paths all
        # over the repo — so triggering only on the manifest and the skills tree let a cited
        # target be deleted or renamed under docs/, postman/, orgs/ with the check skipped,
        # which is precisely the drift it exists to catch. These are the script's own
        # _PATH_ROOTS and _ROOT_FILES; tests/test_pr_gate.py reads them back out of the
        # script and fails if the two lists diverge. Broad selection is affordable here
        # because this is the cheapest check in the matrix (~0.1s).
        triggers=[".agents/", ".claude/", ".cursor/", ".github/", "config/", "datasets/",
                  "docs/", "force-app/", "orgs/", "postman/", "robot/", "scripts/",
                  "skills/", "tasks/", "templates/", "unpackaged/",
                  "AGENTS.md", "CLAUDE.md", "REVIEW.md", "README.md", "cumulusci.yml"],
        deps=[], gating=True,
    ),
    dict(
        name="plan_readme_consistency",
        # --strict: without it, operation/externalId mismatches and missing-object
        # rows are WARN-only and exit 0 — a stale object table would pass the gate
        # silently, the same "passes by absence" defect class this check exists to
        # catch in the first place (pack 147).
        cmd=["python", "scripts/ai/check_plan_readme_consistency.py", "--strict"],
        # The validator itself, not only the data it validates: a semantic regression in it
        # otherwise merges with only `agent_tooling`'s syntax scan having looked at the file,
        # and nothing having run it. Same for the generator that produces the READMEs this
        # check reads — a PR touching only generate_plan_readme.py (no datasets/sfdmu/ file)
        # would otherwise skip the one check that verifies its output against export.json/CSVs.
        # scripts/validate_sfdmu_v5_datasets.py is a trigger for the identical reason: both
        # README scripts call directly into SFDMUValidator (_normalized_object_sets,
        # _resolve_operation, _is_js_truthy) and _SKIP_SEGMENTS, so a semantic change there
        # (e.g. widening _resolve_operation to numeric enum indices) can regress how this
        # check reads real README/export.json content without touching either README script
        # or any datasets/sfdmu/ file — `sfdmu_datasets`/`sfdmu_csv_expectation` selecting on
        # it exercises the validator's own logic, not this check's consumption of it.
        # scripts/sfdmu_export.py is a trigger for the same reason one level down: the validator
        # now DELEGATES exactly those primitives (_normalized_object_sets, _resolve_operation,
        # _is_js_truthy, ...) to that module (pack 191), so a parser-only follow-on that edits
        # only sfdmu_export.py changes what this check reads without touching the validator or any
        # README script — the drift the whole extraction is meant to enable, so it must select this.
        triggers=["datasets/sfdmu/", "scripts/ai/check_plan_readme_consistency.py",
                  "scripts/ai/generate_plan_readme.py",
                  "scripts/validate_sfdmu_v5_datasets.py", "scripts/sfdmu_export.py"],
        deps=[], gating=True,
    ),
    dict(
        name="plan_readme_parsing",
        cmd=["python", "tests/test_check_plan_readme_consistency.py"],
        # Synthetic-fixture suite, not a live-tree read: it pins check_plan_readme_consistency.py's
        # own parsing semantics (Pass-column narrowing, a bogus Pass value reported rather than
        # ANY-variant matched, IGNORE_MARKER/seen_objects composition, OMIT_MARKER, KEYLIKE_RE
        # gating) against crafted export.json/README pairs. Before this suite existed, only
        # `plan_readme_consistency` above ran that module — against the repo's real READMEs, which
        # exercise whatever shape they happen to have, not every shape the module's own comments
        # document handling (round 18 of PR #406's review, pack 147: no suite caught a regression
        # in these semantics unless a tracked README happened to already be in that exact shape).
        # scripts/sfdmu_export.py: this suite runs check_plan_readme_consistency.py, which calls
        # SFDMUValidator's delegated primitives (normalize_object_sets, ...) that now live in the
        # module (pack 191) — a parser-only edit changes the parsing this suite pins.
        triggers=["tests/test_check_plan_readme_consistency.py",
                  "scripts/ai/check_plan_readme_consistency.py", "scripts/sfdmu_export.py",
                  "tests/_harness.py"],
        deps=[], gating=True,
    ),
    dict(
        name="plan_readme_discovery",
        cmd=["python", "tests/test_check_plan_readme_discovery.py"],
        # find_plan_dirs()/tracked_plan_dirs()/tracked_paths() — this PR's (#406) headline
        # fix, discovering a plan on export.json alone and gating the required-README set on
        # git tracked-ness — had no test of its own before round 21's hosted review (comment
        # 3901323028): plan_readme_parsing above only exercises check_plan()'s README-content
        # parsing, always against a synthetic plan that already has a README. Builds an
        # isolated synthetic git repo per case (tests/test_branch_scope.py's pattern), so it
        # does not read this checkout's real datasets/sfdmu/ tree.
        triggers=["tests/test_check_plan_readme_discovery.py",
                  "scripts/ai/check_plan_readme_consistency.py", "tests/_harness.py"],
        deps=[], gating=True,
    ),
    dict(
        name="generate_plan_readme_writer",
        cmd=["python", "tests/test_generate_plan_readme.py"],
        # write_readme()/generate_block()/resolve_pass_csv() — the generator PR #406 added to
        # close the gate's own gap — had no test of its own before round 21's hosted review
        # (comment 3901323059): marker-preservation on regenerate, the --force wholesale-
        # replace path, and the per-pass CSV resolution rule mirroring
        # _objects_owing_root_csv were unguarded but for the module's own comments.
        # scripts/sfdmu_export.py: runs generate_plan_readme.py -> check_plan_readme_consistency.py
        # -> SFDMUValidator's delegated primitives, now in the module (pack 191).
        triggers=["tests/test_generate_plan_readme.py", "scripts/ai/generate_plan_readme.py",
                  "scripts/ai/check_plan_readme_consistency.py", "scripts/sfdmu_export.py",
                  "tests/_harness.py"],
        deps=[], gating=True,
    ),
    dict(
        name="erd_doc_counts",
        cmd=["python", "tests/erd/test_erd_doc_counts.py"],
        # Files the suite reads: doc citations, ERD data/diagrams and both domain maps.
        # doc-consistency/ was here and the suite never reads it — over-selection is matrix
        # drift in a matrix whose job is preventing drift.
        triggers=["tests/_harness.py", "docs/erds/", "skills/revenue-cloud-data-model/",
                  "skills/schema-validation/",
                  "scripts/ai/README.md", "tests/erd/test_erd_doc_counts.py",
                  "scripts/erd/", ".claude/skill-manifest.yml"],
        deps=[], gating=True,
    ),
    dict(
        name="erd_field_gate",
        cmd=["python", "tests/erd/test_erd_field_gate.py"],
        # Offline: ERD field metadata against the committed describe snapshot, the shard JSON
        # Schemas, the generated Mermaid files and the viewer payload check.
        triggers=["tests/_harness.py", "docs/erds/", "scripts/erd/", "tests/erd/test_erd_field_gate.py"],
        deps=[], gating=True,
    ),
    dict(
        name="query_erd",
        cmd=["python", "tests/erd/test_query_erd.py"],
        # Offline: the data model lookup on small fixtures, and on the real data from its source and
        # from the skill's copy. Its own check, because the offline suites must not run on docs/erds/:
        # tests/test_pr_gate.py runs the gate on a path in there.
        triggers=["tests/_harness.py", "tests/erd/test_query_erd.py", "scripts/ai/query_erd.py", "docs/erds/",
                  "skills/revenue-cloud-data-model/scripts/"],
        deps=[], gating=True,
    ),
    dict(
        name="postman_collection",
        cmd=["python", "tests/repo/test_validate_collection.py"],
        # Offline: validator rules on small fixture collections, and the checked-in collection
        # with no errors or warnings. Coverage is read from the API viewer, so it is an input.
        triggers=["postman/", "docs/api/index.html", "tests/repo/test_validate_collection.py"],
        deps=[], gating=True,
    ),
    dict(
        name="erd_validator_describe",
        cmd=["python", "tests/erd/test_erd_validator_describe.py"],
        # Offline (subprocess mocked): not found vs errored describes, retries, --patch refused
        # and exit 1 on an errored object, gatedBy reads as expected absent, per-field drift listed.
        # Reads erd-data.json (the AssetTag gate, Product2 fields), so docs/erds/ is an input.
        triggers=["tests/_harness.py", "docs/erds/", "scripts/erd/", "tests/erd/test_erd_validator_describe.py"],
        deps=[], gating=True,
    ),
    dict(
        name="sfdmu_csv_expectation",
        cmd=["python", "tests/sfdmu/test_sfdmu_csv_expectation.py"],
        # Gating for its own reason, independent of `sfdmu_datasets` below: this suite is about
        # whether the validator still asks for a root CSV where one is owed. It runs on synthetic
        # fixtures, so it is green on a clean tree and can gate regardless of what the live
        # validator finds.
        #
        # `datasets/sfdmu/` IS a trigger, and the reason is worth keeping because it was wrong once
        # in each direction. The suite began hermetic — synthetic tempdirs only — so the trigger was
        # over-selection and was dropped. Then it gained `live_baseline()`, which asserts the real
        # tree's finding counts (0 Critical, 0 High, since pack 110 removed the unwired
        # mfg-multicurrency plan that carried the last High findings) so the sites quoting those
        # numbers cannot drift. That made the suite dataset-reading: a `datasets/` edit that changes
        # the live baseline (say, reintroducing an unwired plan with zero-byte CSVs) has to select
        # the suite that would fail on it, or the red is only deferred onto the next unrelated PR
        # that touches the validator.
        #
        # The doc trees below are triggers for that same reason, one round later and found by the
        # `no suite reads a file that cannot select it` guard rather than by review: the suite now
        # discovers every site quoting the baseline and pins the case count quoted in
        # `scripts/ai/README.md`, so a prose edit in any of those trees is exactly a change that can
        # fail it. Broad selection is the honest cost of asserting over prose; the alternative is an
        # assertion whose triggering edit does not run it.
        # `baseline_sites()`'s `roots` once rglobbed the whole `tests/` tree, which is why a bare
        # `tests/` prefix lived here — a baseline quotation added or edited in a *sibling* suite had
        # to be reachable, or it would be the unreachable forcing-function shape twice over in the
        # same check. `roots` has since been narrowed to the one file under `tests/` it actually
        # reads (`tests/test_pr_gate.py` — verified nothing else there matches its pattern), so the
        # bare prefix now over-selects: it runs this check for every unrelated edit under `tests/`,
        # the same matrix drift the `erd_doc_counts` trigger comment above names. Listed explicitly
        # instead — this suite's own file, so self-edits still select it (nothing else does that for
        # a suite that names no path of its own), plus the one sibling `baseline_sites()` reads.
        # scripts/sfdmu_export.py: this suite loads the validator, which delegates its parsing
        # primitives to the module (pack 191) — a parser-only edit changes the validator behavior
        # this suite asserts (root-CSV expectation, live baseline) without touching the validator.
        triggers=["scripts/validate_sfdmu_v5_datasets.py", "scripts/sfdmu_export.py",
                  "tests/sfdmu/test_sfdmu_csv_expectation.py", "tests/_harness.py",
                  "tests/test_pr_gate.py", "datasets/sfdmu/",
                  "AGENTS.md", "scripts/ai/", "docs/features/", "skills/"],
        deps=[], gating=True,
    ),
    dict(
        name="sfdmu_export_parser",
        cmd=["python", "tests/sfdmu/test_sfdmu_export.py"],
        # The shared, dependency-free export.json parsing primitives (pack 191) and the
        # validator delegators that must not drift back apart from them. Hermetic — synthetic
        # inputs only, green on a clean tree — so it gates for its own reason. Triggers are
        # exactly the files the suite reads: the module, the validator (its delegation
        # assertions), and the suite itself.
        triggers=["tests/_harness.py", "scripts/sfdmu_export.py", "scripts/validate_sfdmu_v5_datasets.py",
                  "tests/sfdmu/test_sfdmu_export.py"],
        deps=[], gating=True,
    ),
    dict(
        name="repo_paths_shared",
        cmd=["python", "tests/script_tools/test_repo_paths.py"],
        # The shared git-tracking helpers (scripts/repo_paths.py, pack 167 — one copy of
        # "which of these paths does git track", now used by both the plan-README gate and
        # diff_schemas.py's --impact report) plus the diff_schemas object-name parsing fix
        # (delegates to the subquery-aware sfdmu_export.extract_object_name). Hermetic —
        # synthetic tempdir git repos only, green on a clean tree — so it gates for its own
        # reason. Triggers are exactly the files the suite reads: the shared module, the
        # diff_schemas caller it loads, the sfdmu_export parser diff_schemas delegates to,
        # and the suite itself. This is also the only check that runs on a diff_schemas edit.
        triggers=["tests/_harness.py", "scripts/repo_paths.py", "scripts/erd/schema_diff/diff_schemas.py",
                  "scripts/sfdmu_export.py", "tests/script_tools/test_repo_paths.py"],
        deps=[], gating=True,
    ),
    dict(
        name="branch_scope",
        cmd=["python", "tests/test_branch_scope.py"],
        # The last two are read by the suite, which asserts both cite its current size — so
        # editing either without selecting this check is how a stale count survives.
        triggers=["tests/_harness.py", "scripts/ai/check_branch_scope.py", "tests/test_branch_scope.py",
                  "scripts/ai/README.md", "skills/audit-review/SKILL.md"],
        deps=[], gating=True,
    ),
    dict(
        name="api_version_pins",
        cmd=["python", "scripts/ai/bump_api_version.py", "--check"],
        # Every API-version pin in the script's scope is at the target, and every rule still
        # matches its own probe. Any tracked file can hold a pin, so a trigger list mirroring the
        # rule scopes would drift from them; like release_refs it always runs (about one second).
        triggers=["scripts/ai/bump_api_version.py"], always=True,
        deps=[], gating=True,
    ),
    dict(
        name="bump_api_version",
        cmd=["python", "tests/test_bump_api_version.py"],
        # Keeps release-provenance and floor lines protected by their own text, by a dry run to
        # the next version. The repo-wide pin check is the always-run api_version_pins. Triggers
        # are the script, its suite, cumulusci.yml (the target it reads), and the files whose lines it asserts on.
        triggers=["tests/_harness.py", "scripts/ai/bump_api_version.py", "tests/test_bump_api_version.py", "cumulusci.yml",
                  "skills/expression-sets/scripts/expression_sets/_client.py",
                  "skills/context-service/assets/contextServiceLifecycle.apex",
                  "unpackaged/post_build_support/classes/RLM_DecisionTableManagerController.cls",
                  "unpackaged/post_mcp_custom/classes/RLM_CloneSalesTransaction.cls",
                  "unpackaged/post_mcp_custom/classes/RLM_CloneSalesTransactionTest.cls"],
        deps=[], gating=True,
    ),
    dict(
        name="node_line",
        cmd=["python", "tests/toolchain/test_node_line.py"],
        # Every file that names the Node major line, so bumping any one alone runs the check that
        # they still agree with .nvmrc. Its own check rather than a STDLIB_SUITES entry: a Dockerfile
        # or workflow edit should cost this sub-second suite, not the whole offline bundle.
        # .gitignore: it also checks that the bytecode cache .envrc sets up is ignored.
        triggers=[".nvmrc", ".envrc", ".gitignore", "package.json", "docker/Dockerfile",
                  ".github/workflows/",
                  "scripts/bash/update-toolchain.sh", "tests/toolchain/test_node_line.py",
                  # The instructions that name the line, which the suite also compares. Every
                  # guide, since the suite also checks none of them loads nvm a second way or
                  # writes pyenv lines into a shell startup file.
                  "docs/guides/",
                  "skills/troubleshooting/SKILL.md", "skills/toolchain/SKILL.md",
                  "skills/toolchain/references/workstation-audit.md",
                  "skills/toolchain/references/verification-handoff.md",
                  "skills/toolchain/references/managed-workstations.md",
                  "README.md", "CONTRIBUTING.md", "docker/README.md",
                  "tasks/rlm_validate_setup.py"],
        deps=[], gating=True,
    ),
    dict(
        name="dockerignore",
        cmd=["python", "tests/repo/test_dockerignore.py"],
        # A locally built image copies the working tree, so a git-ignored folder missing from
        # .dockerignore is baked into it (todo 357). The suite compares the two ignore files and
        # checks that every tracked file still reaches the build context, so a file force-added
        # anywhere .dockerignore excludes (most of it at any depth) is an input too. A trigger
        # list mirroring those patterns would drift from them, so like agent_tooling it always
        # runs; it takes about three seconds.
        triggers=[".dockerignore", ".gitignore", "tests/repo/test_dockerignore.py"], always=True,
        deps=[], gating=True,
    ),
    dict(
        name="doc_build_steps",
        cmd=["python", "tests/test_doc_build_steps.py"],
        # The suite walks every .md in the repo, so any .md must be able to select it.
        # With prefixes alone, live `step N of <flow>` citations in the root README and in
        # seven datasets/**/README.md files could be edited with this check skipped —
        # cumulusci.yml covered renumbering, but not writing a new wrong citation.
        triggers=["tests/_harness.py", "cumulusci.yml", "tests/test_doc_build_steps.py"],
        suffixes=[".md"],
        deps=["cumulusci"], gating=True,
    ),
    dict(
        name="wait_for_org_readiness_suite",
        cmd=["python", "tests/cci_tasks/test_wait_for_org_readiness.py"],
        # Kept out of stdlib_offline_suites (deps=[]) on purpose: refreshed_tables() imports
        # jinja2.sandbox to evaluate the refresh flow's when: conditions, and one test reads the
        # real flow through CumulusCI's project config (skipped without it). CumulusCI brings
        # Jinja2. requests is declared defensively: the task imports it lazily in its REST path,
        # and the suite stubs it today, so a future test that reaches the real import needs it.
        # Declared here, not inherited from whichever other check a selection happens to
        # include. cumulusci.yml: the refresh flow and its when: gates are what the suite reads.
        # The recipe mapping payloads: every table they map must be in a refresh list.
        triggers=["tasks/rlm_wait_for_org_readiness.py", "tests/cci_tasks/test_wait_for_org_readiness.py",
                  "tasks/rlm_rebuild_search_index.py", "tasks/soql_utils.py",
                  "tasks/rlm_refresh_decision_table.py", "cumulusci.yml",
                  "datasets/tooling/PricingRecipeTableMappings/"],
        deps=["cumulusci", "requests"], gating=True,
    ),
    dict(
        name="extend_stdctx_recovery",
        cmd=["python", "tests/cci_tasks/test_extend_stdctx.py"],
        # Kept out of stdlib_offline_suites (deps=[]) on purpose: tasks/rlm_extend_stdctx.py imports
        # cumulusci.tasks.sfdx/cumulusci.core.keychain unconditionally rather than behind a
        # try/except ImportError fallback — the module was never written to be importable without
        # it, and adding that guard is a bigger footprint than this pack (126 / #264-64) needs.
        # tasks/soql_utils.py: the task reads its options through it (todo 488). cumulusci.yml:
        # the test pins extend_context_definitions' wiring and the creates' when: gates (todo 526).
        triggers=["tests/_harness.py", "tasks/rlm_extend_stdctx.py", "tests/cci_tasks/test_extend_stdctx.py", "tasks/soql_utils.py",
                  "cumulusci.yml"],
        deps=["cumulusci"], gating=True,
    ),
    dict(
        name="cci_task_org_option",
        cmd=["python", "tests/test_cci_task_org_option.py"],
        # Imports every task class in tasks/ the way cci does and asserts the ones that read
        # org_config set salesforce_task, without which cci rejects --org (todo 244).
        triggers=["tests/_harness.py", "tasks/", "cumulusci.yml", "tests/test_cci_task_org_option.py"],
        deps=["cumulusci"], gating=True,
    ),
    dict(
        name="promotions_task",
        # Offline definition, payload and apply/revert flow of manage_promotions (todo 186).
        # Run through pytest (its `__main__` calls pytest.main); FlowWiringTests reads
        # cumulusci.yml with PyYAML. pyproject.toml shapes pytest collection.
        cmd=["python", "-m", "pytest", "-q", "tests/test_promotions_task.py", "tests/cci_tasks/test_promotions_setup.py"],
        # tasks/soql_utils.py: the task reads its options through it (todo 488).
        # The setup tasks build on the overlay task and the settings helpers. FlowWiringTests also reads
        # every shipped expression set, settings file and org definition.
        triggers=["tasks/rlm_promotions.py", "skills/promotions/assets/", "tests/test_promotions_task.py",
                  "tasks/rlm_promotions_setup.py", "tests/cci_tasks/test_promotions_setup.py",
                  "tasks/rlm_expression_set_connect.py", "tasks/rlm_configure_product_discovery_settings.py",
                  "skills/expression-sets/scripts/", "datasets/expression_set_overlays/",
                  "force-app/main/default/expressionSetDefinition/", "unpackaged/", "orgs/",
                  "tasks/soql_utils.py", "cumulusci.yml", "pyproject.toml",
                  "tests/_harness.py", "tests/conftest.py"],
        deps=["pytest", "PyYAML", "requests"], gating=True,
    ),
    dict(
        name="cci_task_option_values",
        cmd=["python", "tests/cci_tasks/test_cci_task_option_values.py"],
        # Task options in cumulusci.yml are values, not {description, required} specs (todo 492).
        triggers=["cumulusci.yml", "tasks/rlm_assign_permission_set_groups.py",
                  "tests/cci_tasks/test_cci_task_option_values.py",
                  # the suite imports the shared check() aggregator (todo 568)
                  "tests/_harness.py"],
        deps=["cumulusci"], gating=True,
    ),
    dict(
        name="sfdmu_id_lookup_wiring",
        cmd=["python", "tests/sfdmu/test_sfdmu_id_lookup_wiring.py"],
        # LoadSFDMUData's parent-Id lookup step (todo 298): the sf CLI org is never the access
        # token, and every load runs in a temp copy that leaves the tracked plan untouched. Also
        # DeleteSFDMUData's named-sobjects teardown of the all-Upsert qb-pricing plan.
        triggers=["tests/_harness.py", "tasks/rlm_sfdmu.py", "scripts/sfdmu_id_lookups.py", "scripts/sfdmu_export.py",
                  "tasks/soql_utils.py",  # rlm_sfdmu's boolean and sobjects options (todo 488)
                  "datasets/sfdmu/qb/en-US/qb-rating-entitlements/",
                  "datasets/sfdmu/qb/en-US/qb-rating/",
                  "datasets/sfdmu/qb/en-US/qb-pricing/",
                  # TestSFDMUIdempotency's AssignedTo placeholder case copies qb-dro (todo 329).
                  "datasets/sfdmu/qb/en-US/qb-dro/",
                  # A field the org lacks fails the load: the cases load the shipped transaction types.
                  "datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes/",
                  "tests/sfdmu/test_sfdmu_id_lookup_wiring.py"],
        deps=["cumulusci"], gating=True,
    ),
    dict(
        name="aaf_tasks",
        cmd=["python", "tests/cci_tasks/test_aaf_tasks.py"],
        # The mfg-aaf load resolves every parent before SFDMU loads anything and reads the facts
        # back; the extraction refuses a fact without its category code. Runs the shipped plan.
        triggers=["tests/_harness.py", "tasks/rlm_aaf_load.py", "tasks/rlm_checked_load.py", "tasks/rlm_sfdmu.py",
                  "tasks/soql_utils.py", "scripts/sfdmu_id_lookups.py", "scripts/sfdmu_export.py",
                  "scripts/sfdmu_conditional_steps.py",
                  "scripts/post_process_extraction.py", "datasets/sfdmu/mfg/en-US/mfg-aaf/",
                  # The facts' revenues are quantity times these list prices.
                  "datasets/sfdmu/mfg/en-US/mfg-pricing/PricebookEntry.csv",
                  # The task classes, plan path, permission set grants and forecast range are pinned.
                  "cumulusci.yml", "unpackaged/post_manufacturing_aaf/",
                  "tests/cci_tasks/test_aaf_tasks.py"],
        deps=["cumulusci"], gating=True,
    ),
    dict(
        name="mfg_rebates",
        cmd=["python", "tests/cci_tasks/test_rebates.py"],
        # The job deploy leaves a job on the org alone and puts the org's own back when a requested
        # replacement fails; the load stops without that job and reads back what it wrote.
        triggers=["tests/_harness.py", "tasks/rlm_dpe_definition.py", "tasks/rlm_checked_load.py",
                  "tasks/rlm_rebates_load.py", "tasks/rlm_sfdmu.py", "tasks/soql_utils.py",
                  "scripts/sf_errors.py", "scripts/sfdmu_id_lookups.py", "scripts/sfdmu_export.py",
                  "scripts/sfdmu_conditional_steps.py",
                  "datasets/sfdmu/mfg/en-US/mfg-rebates/", "unpackaged/post_manufacturing_rebates/",
                  "scripts/apex/createTestRebateJournal.apex", "cumulusci.yml",
                  "tests/cci_tasks/test_rebates.py"],
        deps=["cumulusci", "PyYAML"], gating=True,
    ),
    dict(
        name="context_node_mapping_merge",
        cmd=["python", "tests/test_context_service_node_mapping_merge.py"],
        # tasks/rlm_context_service.py imports cumulusci and requests unconditionally (as
        # extend_stdctx_recovery's module does), and borrows the sibling-merge helpers from
        # skills/context-service/scripts/context_service/_apply.py and the mapping-rule check from the offline
        # validator, so a change to any of them runs this suite.
        triggers=["tasks/rlm_context_service.py", "skills/context-service/scripts/context_service/_apply.py",
                  "skills/context-service/scripts/context_service/_stored.py", "skills/context-service/scripts/context_service/_payload.py",
                  "skills/context-service/scripts/validate_context_plan.py",
                  "tests/_harness.py", "tests/test_context_service_node_mapping_merge.py"],
        deps=["cumulusci", "requests"], gating=True,
    ),
    dict(
        name="context_stored_state",
        cmd=["python", "tests/test_context_stored_state.py"],
        # Runs both apply paths, the CCI task and the scripts, against one fake platform.
        triggers=["tasks/rlm_context_service.py", "skills/context-service/scripts/",
                  "skills/context-service/references/toolkit-scripts.md",
                  "skills/context-service/assets/contextServiceLifecycle.apex",
                  "tests/_harness.py", "tests/test_context_stored_state.py"],
        deps=["cumulusci", "requests"], gating=True,
    ),
    dict(
        name="context_apply_failures",
        cmd=["python", "tests/test_context_apply_failures.py"],
        # Both apply paths against a fake org that refuses each request in turn.
        triggers=["tasks/rlm_context_service.py", "skills/context-service/scripts/",
                  "skills/context-service/references/toolkit-scripts.md",
                  "skills/context-service/assets/contextServiceLifecycle.apex",
                  "tests/_harness.py", "tests/test_context_apply_failures.py"],
        deps=["cumulusci", "requests"], gating=True,
    ),
    dict(
        name="cci_reference_drift",
        cmd=None,  # regenerate, then require a clean tree — see run_cci_reference_drift
        # The generated files themselves are triggers: they carry a "do not edit" banner, so a
        # hand edit to one is the exact case this check adjudicates, and it cannot adjudicate
        # what it is not selected for.
        triggers=["cumulusci.yml", "scripts/ai/generate_cci_reference.py",
                  "skills/cci-orchestration/references/tasks-reference.md",
                  "skills/cci-orchestration/references/flows-reference.md",
                  "skills/cci-orchestration/references/feature-flags.md"],
        deps=["PyYAML"], gating=True,
    ),
    dict(
        name="stdlib_offline_suites",
        cmd=None,  # expanded at runtime — see STDLIB_SUITES
        # `docs/references/` is a non-code input one of these suites reads and asserts against (the
        # usage-consumption skill's stated check count), so editing it could invalidate a suite that
        # was not selected to notice.
        # docker/rlm-cli: test_check_script_contract.py starts its `open`.
        triggers=["docker/rlm-cli", "tasks/", "scripts/", "tests/", "datasets/", "cumulusci.yml",
                  "force-app/", "unpackaged/",
                  # tests/test_qb_usage_orchestrate.py reads the registry: the names
                  # scripts/usage_tools_check.py looks for must be the `usage-tools` need's.
                  "config/org_needs.json",
                  # tests/test_large_stx_favorites.py loads the shipped Favorite file.
                  "config/large_stx_favorites.json",
                  # tests/metadata/test_mfg_component_names.py reads the manufacturing folders in these, and
                  # tests/metadata/test_collection_plan_page_fields.py a page template in the first.
                  "templates/flexipages/standalone/", "templates/layouts/", "templates/objects/",
                  "templates/applications/conditional/",
                  # tests/metadata/test_collections_dashboard_access.py reads this app patch.
                  "templates/applications/patches/billing_ui/",
                  # tests/cci_tasks/test_deploy_expression_sets.py reads it: what it excludes
                  # is never deployed, so the read-back must not expect it.
                  ".forceignore",
                  # tests/cci_tasks/test_configure_revenue_settings_guard.py asserts the task's default pricing
                  # procedure label equals this suite's default, so an edit to either must run it.
                  "robot/rlm-base/tests/setup/configure_revenue_settings.robot",
                  ".agents/", ".claude/", ".cursor/", "skills/", "docs/references/",
                  "AGENTS.md", "CLAUDE.md", "README.md",
                  # tests/toolchain/test_toolchain_audit.py runs the guide's ~/.zshenv NVM block against the
                  # audit's nested-shell check, so an edit to the template must run it.
                  "docs/guides/dev-environment-setup.md",
                  # tests/toolchain/test_validate_setup_pipx.py and tests/toolchain/test_update_toolchain_cci.py
                  # pass it to `pipx runpip`, and the step-5 suite reads its package names.
                  "robot/requirements.txt",
                  # tests/test_commit_signatures.py asserts the re-sign commands it prints are
                  # CONTRIBUTING.md's, so an edit to that recipe must run it.
                  "CONTRIBUTING.md",
                  # tests/skills/apex-security-hardening/test_run_as_probe.py checks the probe pins its class to this file's
                  # sourceApiVersion.
                  "sfdx-project.json",
                  # Loaded by path (spec loader) from tests/robot_resources/test_robot_salesforce_api_auth.py,
                  # so the import-coverage rule cannot see it; named here so an edit to the
                  # library runs its auth suite. tests/toolchain/test_validate_setup_chrome.py loads the
                  # three Chrome helpers the same way and reads the two browser-open resources
                  # (every Chrome session must get the synthetic shadow fix);
                  # tests/robot_resources/test_analytics_setup_helper.py loads AnalyticsSetupHelper.py and
                  # tests/robot_resources/test_record_action_helper.py loads RecordActionHelper.py.
                  "robot/rlm-base/resources/SalesforceAPI.py",
                  "robot/rlm-base/resources/AnalyticsSetupHelper.py",
                  "robot/rlm-base/resources/RecordActionHelper.py",
                  "robot/rlm-base/resources/E2ECommon.robot",
                  "robot/rlm-base/resources/SetupToggles.robot",
                  "robot/rlm-base/resources/WebDriverManager.py",
                  "robot/rlm-base/resources/ChromeOptionsHelper.py",
                  "robot/rlm-base/resources/ChromeDebugHelper.py",
                  # tests/test_check_skill_packaging.py reads the real plugin manifests and
                  # skills.sh.json (the tree the check guards), so an edit must run it.
                  ".claude-plugin/", ".codex-plugin/", "skills.sh.json",
                  # tests/test_build_skills_zip.py reads and pins this workflow's safety
                  # properties, so an edit to the workflow alone must run it.
                  ".github/workflows/skills-zip.yml"],
        deps=[], gating=True,
    ),
    dict(
        name="task_class_loading",
        cmd=["python", "tests/cci_tasks/test_task_class_loading.py"],
        # Offline: loads every task class of cumulusci.yml, and every module of two toolkits, as `cci`
        # does. A class can stop loading by an edit to any module it imports, so those folders are inputs. The
        # suite fails when a skill whose scripts a task uses is missing here.
        triggers=["tasks/", "scripts/", "skills/cci-orchestration/scripts/", "skills/decision-tables/scripts/",
                  "skills/expression-sets/scripts/", "skills/context-service/scripts/",
                  "skills/robot-testing/scripts/",
                  "skills/context-service/references/toolkit-scripts.md",
                  "skills/context-service/assets/contextServiceLifecycle.apex",
                  "skills/product-catalog-loading/scripts/", "skills/sfdmu-data-plans/scripts/",
                  "cumulusci.yml", "tests/_harness.py", "tests/cci_tasks/test_task_class_loading.py"],
        deps=["cumulusci", "PyYAML"], gating=True,
    ),
    dict(
        name="requests_offline_suites",
        cmd=None,  # expanded at runtime — see REQUESTS_SUITES
        # The modules these suites exercise, plus the non-code inputs they read and assert
        # against — the shipped overlay examples and the export fixture. The paths are the ones the
        # trigger-coverage rule named when this check was first added with guessed ones: a suite that
        # reads a file no trigger selects is a suite that can be invalidated without being run.
        # The trigger-coverage rule reads the paths a suite *opens*, not the modules it *imports*, so
        # `tests/test_pr_gate.py` asserts import coverage too.
        triggers=["tasks/rlm_expression_set_connect.py", "tasks/rlm_cml.py",
                  # tests/test_expression_set_schema.py imports the shared check() aggregator.
                  "tests/_harness.py",
                  # tests/cci_tasks/test_soql_option_hardening.py covers these task modules (pack 457, 467).
                  "tasks/soql_utils.py", "tests/cci_tasks/test_soql_option_hardening.py",
                  "tasks/rlm_docgen.py", "tasks/rlm_context_service.py",
                  "skills/document-generation/scripts/",
                  # tests/skills/document-generation/test_docgen_context_tooling.py covers the template command and the DPE link.
                  "skills/context-service/scripts/",
                  "tests/skills/document-generation/test_docgen_context_tooling.py",
                  "tasks/rlm_deactivate_changed_decision_tables.py",
                  "tasks/rlm_create_persona_user.py",
                  "tasks/rlm_deploy_expression_sets.py",
                  "tasks/rlm_refresh_decision_table.py",
                  "tasks/rlm_billing.py",
                  "tasks/rlm_create_approval_email_templates.py",
                  "tasks/rlm_sharing.py",
                  "tasks/rlm_validate_keys.py",
                  "scripts/sfdmu_conditional_steps.py", "scripts/sync_appmenu_from_user.py",
                  # todo 488: its option-reading cases cover these too, and it checks option_flag
                  # against scripts/ux/_flags.to_bool.
                  "scripts/ux/_flags.py", "tasks/rlm_currency.py", "tasks/rlm_test_agents.py",
                  "tasks/rlm_validate_setup.py",
                  # todo 501: the Robot wrappers' option reads.
                  "tasks/rlm_reorder_app_launcher.py", "tasks/rlm_robot_e2e.py",
                  # The suite asserts the labels of the apps the App Launcher step looks for.
                  "templates/applications/",
                  # ensure_pricing_schedules' blank expression_sets_metadata_path resolves to this
                  # directory, which the suite checks exists.
                  "force-app/main/default/expressionSetDefinition/",
                  "tasks/rlm_extend_stdctx.py", "tasks/rlm_manage_decision_tables.py",
                  "tasks/rlm_manage_transaction_processing_types.py",
                  "tasks/rlm_manage_fulfillment_scope_cnfg.py",
                  "tasks/rlm_community.py",
                  "skills/expression-sets/scripts/", "skills/cci-orchestration/scripts/", "tasks/rlm_empty_recycle_bin.py",
                  # tests/skills/cci-orchestration/test_empty_recycle_bin.py checks this page's object names and refusal codes.
                  "skills/cci-orchestration/references/recycle-bin.md",
                  "scripts/sf_token.py",
                  # todo 504: the shared sf --json error helper, and the scripts whose error
                  # branches tests/script_tools/test_sf_cli.py imports and exercises: the template scripts' sites in
                  # skills/document-generation/scripts/ (3), the MCP skill's mcp_org.py, robot-testing's ui_check.py,
                  # both df_workshop scripts, qb_usage, build_quote_to_asset, sync_appmenu,
                  # sf_token, and the persona-user, validate_setup, test_agents and rlm_sfdmu
                  # task sites (each also a trigger in this list). probe_org in the harness is covered by
                  # harness_suites (tests/build_harness/test_execution.py), and
                  # rlm_repair_pricing_schedules by tests/cci_tasks/test_repair_pricing_schedules_toggle.py.
                  "scripts/sf_errors.py", "tests/script_tools/test_sf_cli.py", "skills/usage-consumption/scripts/",
                  "scripts/df_workshop/insert_workshop_quotes.py",
                  "scripts/df_workshop/extract_workshop_quotes.py", "skills/mcp-integration/scripts/",
                  "skills/robot-testing/scripts/", "scripts/session_url.py",
                  "tests/cci_tasks/test_approval_email_templates.py",
                  "datasets/sfdmu/qb/en-US/qb-approvals/EmailTemplate.csv",
                  "tests/skills/cci-orchestration/test_empty_recycle_bin.py",
                  "tests/test_expression_set_schema.py",
                  "tests/cci_tasks/test_rlm_cml_import_failure.py",
                  "tests/cci_tasks/test_rlm_cml_validate.py",
                  "tests/cci_tasks/test_rlm_community.py",
                  # It reads the three placeholders the site deploys substitute.
                  "unpackaged/post_billing_portal/force-app/main/default/networks/",
                  "unpackaged/post_payments/sites/", "unpackaged/post_prm/force-app/main/default/networks/",
                  "tasks/rlm_mcp.py", "tests/test_rlm_mcp_configure.py",
                  # tests/cci_tasks/test_project_api_version.py covers these task modules (pack 479).
                  "tests/cci_tasks/test_project_api_version.py",
                  "tasks/rlm_apply_procedure_plan_overlay.py",
                  "tasks/rlm_sfdmu.py",
                  "tasks/rlm_configure_pricing_recipe_table_mappings.py",
                  "tasks/rlm_repair_pricing_schedules.py",
                  # pack 503: the toggle suite also checks the settings paths cumulusci.yml configures.
                  "tests/cci_tasks/test_repair_pricing_schedules_toggle.py", "cumulusci.yml",
                  "tasks/resources/pricing_settings_disable/",
                  "unpackaged/pre/2_settings/IndustriesPricing.settings-meta.xml",
                  "tasks/rlm_recalculate_permission_set_groups.py",
                  "tasks/rlm_reconfigure_expression_set.py",
                  "tasks/rlm_create_procedure_plan_def.py",
                  "tasks/rlm_bre.py",
                  "tasks/rlm_activate_rates.py",
                  "tasks/rlm_manage_flows.py", "tasks/rlm_manage_expression_sets.py",
                  # pack 495: the remaining tasks read the version through project_api_version too.
                  "scripts/ux/_context.py",  # DEFAULT_API_VERSION, the UX fallback the suite asserts
                  "tasks/rlm_sync_pricing_data.py",
                  "tasks/rlm_refresh_decision_table.py",
                  "tasks/rlm_enable_change_data_capture.py",
                  "tasks/rlm_billing.py",
                  "tasks/rlm_configure_search_index.py",
                  "tasks/rlm_rebuild_search_index.py",
                  "tasks/rlm_context_service.py",
                  "tasks/rlm_stamp_commit.py",
                  "tasks/rlm_reorder_app_launcher.py",
                  "tasks/rlm_create_persona_user.py",
                  "tasks/rlm_publish_agents.py",
                  "tasks/rlm_create_approval_email_templates.py",
                  "tasks/rlm_ux_assembly.py",
                  "tasks/rlm_deploy_expression_sets.py",
                  "tasks/rlm_deactivate_changed_decision_tables.py",
                  "tests/data/expression_set/",
                  "datasets/expression_set_overlays/",
                  "docs/references/expression-set-overlay-examples/",
                  # tests/cci_tasks/test_task_log_identifiers.py loads these task modules as `cci` does, so it
                  # needs CumulusCI too; these are the ones not already named above. It loads several by
                  # a name held in a table, which the import-coverage rule cannot read: add a module
                  # here when a table in that suite gains one.
                  "tests/cci_tasks/test_task_log_identifiers.py",
                  "tasks/rlm_access_report.py", "tasks/rlm_activate_agents.py", "tasks/rlm_agents_common.py",
                  "tasks/rlm_apex_file.py", "tasks/rlm_deactivate_agents.py", "tasks/rlm_dpe_definition.py",
                  "tasks/rlm_enable_dro_fallout_jeopardy.py", "tasks/rlm_fix_scratch_identity.py",
                  "tasks/rlm_promotions.py", "tasks/rlm_quote_to_cash.py", "tasks/rlm_workshop_fixtures.py"],
        # cumulusci too: tests/cci_tasks/test_soql_option_hardening.py imports tasks/rlm_extend_stdctx.py,
        # which subclasses CumulusCI's base classes with no fallback.
        deps=["cumulusci", "requests", "PyYAML"], gating=True,
    ),
    dict(
        name="yaml_offline_suites",
        cmd=["python", "tests/cci_tasks/test_decision_table_tasks.py",
             "tests/metadata/test_cumulusci_when_guards.py",
             "tests/cci_tasks/test_deactivate_changed_decision_tables.py",
             "tests/cci_tasks/test_clm_clause_sets.py",
             "tests/cci_tasks/test_fulfillment_scope_tolerance.py",
             "tests/cci_tasks/test_enable_dro_fallout_jeopardy.py",
             "tests/cci_tasks/test_enable_revenue_insights.py",
             "tests/test_skill_manifest_audit.py",
             "tests/script_tools/test_report_org_needs.py",
             "tests/cci_tasks/test_prepare_constraints_validation.py",
             "tests/doc_snapshot/test_doc_snapshot_presets.py",
             "tests/doc_snapshot/test_snapshot_guard.py",
             "tests/repo/test_workflow_policy.py",
             "tests/repo/test_docker_publish.py",
             "tests/cci_tasks/test_deploy_with_fragments.py",
             "tests/cci_tasks/test_external_credentials.py",
             "tests/cci_tasks/test_access_catalog.py",
             "tests/cci_tasks/test_guided_selling_access.py",
             "tests/metadata/test_brand_independence.py",
             "tests/metadata/test_flag_rules.py",
             "tests/sfdmu/test_load_order.py",
             "tests/sfdmu/test_audit_data_plans.py",
             "tests/build_stamp/test_build_stamp.py",
             "tests/build_stamp/test_stamp_doc_examples.py"],  # run in sequence
        # qb-dro because test_fulfillment_scope_tolerance.py reads its Product2.csv and
        # FulfillmentStepDefinition.csv and asserts the banner's count matches them — adding a
        # usage product to that dataset invalidates the assertion, so it has to select this.
        triggers=["tasks/", "cumulusci.yml", "scripts/ai/skill_manifest.py",
                  # suites here import the shared check() aggregator (todo 568)
                  "tests/_harness.py",
                  ".claude/skill-manifest.yml",
                  "datasets/sfdmu/qb/en-US/qb-dro/",
                  # test_prepare_constraints_validation.py asserts the shipped model sets under here.
                  "datasets/constraints/",
                  "tests/cci_tasks/test_decision_table_tasks.py",
                  "tests/metadata/test_cumulusci_when_guards.py",
                  "tests/cci_tasks/test_deactivate_changed_decision_tables.py",
                  "tests/cci_tasks/test_clm_clause_sets.py",
                  "unpackaged/pre/5_decisiontables/",
                  "unpackaged/post_prm_pricing/decisionTables/",
                  "tests/cci_tasks/test_fulfillment_scope_tolerance.py",
                  "tests/cci_tasks/test_enable_dro_fallout_jeopardy.py",
                  "tasks/rlm_enable_dro_fallout_jeopardy.py",
                  "tests/cci_tasks/test_enable_revenue_insights.py",
                  "tests/test_skill_manifest_audit.py",
                  # test_report_org_needs.py reads the registry (config/, below), every skill's metadata
                  # and cumulusci.yml, through the generator and the org reader.
                  "scripts/report_org_needs.py", "scripts/ai/generate_skill_manifest.py",
                  "scripts/verify_org_state.py", "skills/", "tests/script_tools/test_report_org_needs.py",
                  # Those two import these when they start.
                  "scripts/_output_root.py", "scripts/soql_literal.py", "scripts/ai/analyze_agent_tooling.py",
                  "tests/cci_tasks/test_prepare_constraints_validation.py",
                  # test_access_catalog.py checks the shipped catalog and baseline against cumulusci.yml.
                  "config/", "tests/cci_tasks/test_access_catalog.py",
                  # test_guided_selling_access.py also reads the four guided selling bundles (unpackaged/).
                  "tests/cci_tasks/test_guided_selling_access.py",
                  # test_brand_independence.py scans every deployed folder, the page templates and the
                  # qb product plan for a name only the QuantumBit bundle ships, and compares the images
                  # the manufacturing product plan names with the bundle that ships them.
                  "templates/", "datasets/sfdmu/qb/", "datasets/sfdmu/mfg/en-US/mfg-pcm/",
                  "tests/metadata/test_brand_independence.py",
                  # test_flag_rules.py checks config/flag_rules.yml against every shipped scenario, and
                  # scans the deployed folders and the page templates as scripts/ux assembles them.
                  "scripts/build_harness/scenarios.json", "scripts/ux/", "tests/metadata/test_flag_rules.py",
                  # test_load_order.py compares the custom fields every plan fills with those deployed before it.
                  "datasets/sfdmu/", "scripts/sfdmu_export.py", "tests/sfdmu/test_load_order.py",
                  # test_flag_rules.py also compares the guided selling answers with the product values and the index fields.
                  "datasets/sfdmu/mfg/en-US/mfg-guidedselling-products/", "datasets/search_index/",
                  # It also checks that this script names every manufacturing document template.
                  "scripts/apex/activateMfgDocgenTemplates.apex",
                  # test_audit_data_plans.py compares the audit's known findings with the load tasks of
                  # cumulusci.yml. Listed: the script it runs, what that imports, and the folder whose
                  # newest schema snapshots that looks for.
                  "scripts/audit_data_plans.py", "scripts/ai/check_sfdmu_layering.py",
                  "scripts/sfdmu_id_lookups.py", "scripts/sf_rest.py",
                  "scripts/erd/schema_diff/", "tests/sfdmu/test_audit_data_plans.py",
                  # The build stamp reads a v1 record's feature flags through PyYAML. Its suite also
                  # scans every module of the package; the second one compares the page's examples
                  # with the fixtures. The stamp records the API version of sfdx-project.json, and
                  # both import the package through scripts/__init__.py.
                  "scripts/__init__.py", "scripts/build_stamp/", "tests/fixtures/build_stamp/", "tests/build_stamp/test_build_stamp.py", "sfdx-project.json",
                  "docs/features/git-commit-stamping.md", "tests/build_stamp/test_stamp_doc_examples.py",
                  # The doc snapshot CLI reads presets.yaml through PyYAML; its offline
                  # suites live here rather than in STDLIB_SUITES for that reason.
                  "scripts/doc_snapshot/", "tests/doc_snapshot/test_doc_snapshot_presets.py",
                  "tests/doc_snapshot/test_snapshot_guard.py", "tests/fixtures/doc_snapshot_guard/",
                  # The workflow security policy (SHA pins, allowed owners, permissions, no
                  # interpolation in run:) parses the YAML, so any workflow or local-action change selects it.
                  ".github/workflows/", ".github/actions/", "tests/repo/test_workflow_policy.py",
                  # It also checks the paths that start the browser suite's workflow: these must exist there.
                  "scripts/setup_ui/", "scripts/session_url.py", "scripts/scratch_password.py", "scripts/sf_errors.py",
                  "scripts/ai/check_robot_session_urls.py",
                  # docker-publish's :latest rule runs the workflow's own coordinates script.
                  "tests/repo/test_docker_publish.py",
                  # quote_est_tax: the partner permission set and the setting must deploy with
                  # the flag off and on, and no other settings file (unpackaged/pre, a scratch
                  # def) may set enableQuoteEstimatedTaxCPQ behind the flag's back.
                  "tests/cci_tasks/test_deploy_with_fragments.py", "unpackaged/pre/", "unpackaged/post_prm/",
                  "unpackaged/post_quote_est_tax_settings/", "orgs/", "force-app/main/default/settings/",
                  "templates/",
                  # todo 481: the SalesforceContractsExtCredentials AwsAccountId is a placeholder
                  # deploy_post_integrations fills in the deploy zip. The suite scans every file, of any
                  # type, under unpackaged/, force-app/ and templates/ for a committed 12-digit
                  # parameterValue.
                  "tests/cci_tasks/test_external_credentials.py", "unpackaged/", "force-app/",
                  # It also asserts the launchers forward RLM_AWS_ACCOUNT_ID by name only.
                  "docker/rlm", "docker/compose.yaml", ".devcontainer/devcontainer.json"],
        # cumulusci and requests too: tests/cci_tasks/test_access_catalog.py imports the assignment and
        # recalculation tasks, which subclass CumulusCI's base classes and import requests.
        deps=["cumulusci", "requests", "PyYAML"], gating=True,
    ),
    dict(
        # The scratch org password is random and checked, and no setup step fills in the form for it. The
        # checks on the Apex script and on typing report a file, a line and a rule without quoting the line.
        name="scratch_org_password",
        cmd=["python", "tests/setup_ui/test_scratch_org_password.py"],
        triggers=["scripts/apex/setScratchOrgPassword.apex", "scripts/scratch_password.py", "scripts/setup_ui/",
                  "robot/", "tasks/", "cumulusci.yml", "tests/_harness.py", "tests/setup_ui/test_scratch_org_password.py"],
        deps=["cumulusci", "PyYAML"], gating=True,
    ),
    dict(
        # No anonymous Apex script of the build hides a failure in a catch, and no step ignores one.
        name="apex_scripts_fail_on_error",
        cmd=["python", "tests/test_apex_scripts_fail_on_error.py"],
        triggers=["scripts/apex/", "cumulusci.yml", "tests/_harness.py", "tests/test_apex_scripts_fail_on_error.py"],
        deps=["PyYAML"], gating=True,
    ),
    dict(
        # Robot results must never hold a session URL: runs the real setup/E2E navigation
        # keywords in a Robot process against a fake sf and a stub SeleniumLibrary, then scans
        # output.xml/log.html (incl. log.html's compressed strings). No org or browser needed.
        # The real SeleniumLibrary is a dependency so the suite can check its log-level slot
        # table against the installed signatures (it fails, not skips, without it under CI).
        name="robot_session_url_suite",
        cmd=["python", "tests/robot_resources/test_robot_session_url_logging.py"],
        triggers=["robot/", "tasks/", "scripts/ai/check_robot_session_urls.py", "tests/robot_resources/test_robot_session_url_logging.py",
                  # What SessionUrlGuard.py loads.
                  "scripts/session_url.py", "scripts/scratch_password.py", "scripts/sf_errors.py"],
        # It also loads every setup-suite task module, one of which imports requests.
        deps=["robotframework", "robotframework-seleniumlibrary", "requests"], gating=True,
    ),
    dict(
        name="docgen_suite",
        # Two pytest-style suites, one in tests/skills/document-generation/ and one in tests/metadata/ (the harness
        # directories below hold ~30 more). The first's tests are methods of `class Test…` bodies and
        # the second's are plain pytest functions, so both are invoked through pytest; each `__main__`
        # hands its file to pytest.main, so running a file directly with `python` works too (before
        # that, a direct run exited 0 having run nothing).
        # test_docgen_template_tokens.py compares the shipped templates with their data mappers.
        cmd=["python", "-m", "pytest", "-q", "tests/skills/document-generation/test_docgen_helpers.py", "tests/metadata/test_docgen_template_tokens.py"],
        # pyproject.toml carries [tool.pytest.ini_options], so it shapes what this command
        # collects — a change there that breaks collection has to select the pytest checks.
        # scripts/sf_errors.py: the template generate and manage scripts import it for their sf failure text.
        triggers=["skills/document-generation/scripts/",
                  "tests/skills/document-generation/test_docgen_helpers.py", "tests/metadata/test_docgen_template_tokens.py",
                  "unpackaged/post_docgen/", "unpackaged/post_manufacturing_docgen/", "pyproject.toml",
                  "tests/_harness.py", "tests/conftest.py", "scripts/sf_errors.py", "scripts/sf_token.py"],
        deps=["pytest"], gating=True,
    ),
    dict(
        # 30 pytest suites under tests/build_harness/ and tests/txn_data_harness/ that no
        # check ran and no report mentioned, because discovery used a non-recursive listing.
        # They pass; build_harness needs 3.11+ for enum.StrEnum. No count here on purpose —
        # nothing offline can verify one, and it had already drifted once. Running them found a real
        # 264 regression: test_cli.py still asserted api-version 67.0 after commit 66f193f9
        # bumped the harness to 68.0 — a stale assertion nothing had executed since.
        name="harness_suites",
        cmd=["python", "-m", "pytest", "-q",
             "tests/build_harness", "tests/txn_data_harness"],
        # pyproject.toml sets testpaths/python_files/addopts for these two directories, so a
        # collection change there must select this check rather than land unexercised.
        # tui-cci because tests/build_harness/test_tui_launcher.py copies and executes that
        # root launcher: nothing else in the matrix claimed it, so a launcher regression could
        # pass the gate with its own existing test unrun.
        # tasks/rlm_quote_to_cash.py: the CCI wrapper of `cli quote-to-cash`, loaded by
        # tests/txn_data_harness/test_quote_to_cash.py.
        # scripts/sf_errors.py: harness/execution.py's probe_org reports sf failures through it.
        # scripts/usage_tools_check.py: `cli rate` calls it before it sends any Apex.
        # scripts/_output_root.py places the run manifests; a test compares with soql_literal.py.
        # cumulusci.yml, force-app/ and unpackaged/: tests/build_harness/test_snapshot_runs.py checks
        # prepare_snapshot_org, and that every Active scheduled flow in those folders is in it.
        triggers=["scripts/build_harness/", "skills/txn-data-harness/", "scripts/txn_data_harness/",
                  "tests/build_harness/", "tests/txn_data_harness/", "tests/_harness.py", "tests/conftest.py",
                  "pyproject.toml",
                  "tui-cci", "tasks/rlm_quote_to_cash.py", "scripts/sf_errors.py",
                  "scripts/usage_tools_check.py", "scripts/build_pde_dev_r1.sh",
                  "scripts/_output_root.py", "scripts/soql_literal.py",
                  "cumulusci.yml", "force-app/", "unpackaged/",
                  # The harness and the TUI check a build's flags through this module before an org exists.
                  "tasks/flag_rules.py", "config/flag_rules.yml", "config/isolated-build-excludes.txt",
                  "config/verification-profiles.yml"],
        deps=["pytest", "PyYAML", "textual", "requests"], min_python=(3, 11), gating=True,
    ),
    dict(
        # Kept out of stdlib_offline_suites on purpose: this suite invokes pr_gate.py as a
        # subprocess, so running it from inside a check that a `tests/` change selects
        # would nest the gate inside itself. Its own probe paths select only checks that
        # do not run it, which bounds the nesting at one level.
        name="pr_gate_suite",
        cmd=["python", "tests/test_pr_gate.py"],
        # prepare-rlm-org.yml is read by the suite, which asserts its CumulusCI pin matches
        # PINS here. Without it as a trigger the two workflows could drift apart while this
        # gate reported success — the cross-workflow guarantee unenforced from one side. The
        # scripts/ai/ prefix rather than pr_gate.py alone because the suite also reads
        # skill_manifest.py's audited roots and analyze_agent_tooling.py's required-file
        # lists, to prove the matrix still selects on them.
        #
        # tests/ because this suite holds the meta-check that every *other* suite's reads are
        # selectable. Without it, a PR could add a repo-file read to a suite and omit the
        # trigger, and the one check that would have caught the omission never ran. The suite
        # runs the gate as a subprocess, so this widening risks nesting — bounded by the
        # fixtures it feeds those runs, which main_with() asserts never select this check.
        #
        # pr-checks.yml is the job that runs this gate on a pull request, and the suite asserts
        # it cannot be defanged (no paths filter, full history, pins from --requirements). That
        # guarantee has to hold from this side too: an edit to the workflow alone must run the
        # suite that judges it. The enumeration gate below demanded this trigger the moment the
        # assertion was written, which is the intended order.
        #
        # robot/requirements.txt is read by the suite, which asserts the Robot Framework and
        # SeleniumLibrary pins here equal the ones declared there, so an edit to either side
        # has to run it.
        #
        # .claude/skill-manifest.yml because the suite reads the generated files the manifest
        # declares, which analyze_agent_tooling.py now takes from it instead of a hardcoded list.
        triggers=["scripts/ai/", "tests/", ".github/workflows/prepare-rlm-org.yml",
                  ".claude/skill-manifest.yml",
                  ".github/workflows/pr-checks.yml", "robot/requirements.txt"],
        deps=[], gating=True,
    ),
    dict(
        name="sfdmu_datasets",
        cmd=["python", "scripts/validate_sfdmu_v5_datasets.py"],
        # scripts/sfdmu_export.py: the validator this runs delegates its parsing primitives to the
        # module (pack 191), so a parser-only edit changes what this live-tree scan finds.
        triggers=["datasets/", "scripts/validate_sfdmu_v5_datasets.py", "scripts/sfdmu_export.py"],
        deps=[], gating=True,
    ),
    dict(
        name="sfdmu_layering",
        cmd=["python", "scripts/ai/check_sfdmu_layering.py"],
        # Cross-plan, so any plan's data can change what it finds: a `$$` lookup that can't
        # resolve, or a record two shapes write with different values (todo 325).
        # docs/erds/erd-data.json tells it which relationships an object has.
        triggers=["datasets/sfdmu/", "scripts/ai/check_sfdmu_layering.py", "scripts/sfdmu_export.py",
                  "docs/erds/erd-data.json"],
        deps=[], gating=True,
    ),
    dict(
        name="data_plan_audit",
        cmd=["python", "scripts/audit_data_plans.py", "audit"],
        # Offline: the plans against the active release's committed describe snapshot (todo 321).
        # A plan change can select a field the release doesn't have or a value a restricted
        # picklist won't take; the manifest names the active release, so a release bump selects it.
        triggers=["datasets/sfdmu/", "scripts/audit_data_plans.py",
                  "scripts/ai/check_sfdmu_layering.py", "scripts/sfdmu_export.py",
                  "scripts/erd/schema_diff/", ".claude/skill-manifest.yml"],
        deps=[], gating=True,
    ),
    dict(
        # pytest-style suites (module-level test_ functions), invoked through pytest. The two
        # that had no `__main__` (billing_portal_config, create_invoice_schedulers) now end with
        # one that hands the file to pytest.main, so a direct `python tests/<name>.py` runs them. test_billing_portal_config asserts prepare_billing_portal's step gating
        # (billing + billing_portal on all steps; billing_portal_deploy only on the bundle
        # steps); test_generate_cci_reference pins _scan_when_clauses' exact-flag matching, so
        # cumulusci.yml and generate_cci_reference.py are its triggers. test_create_invoice_schedulers
        # (todo 379) covers create_invoice_schedulers in tasks/rlm_billing.py, its shipped samples and
        # its prepare_billing wiring; it patches requests.post, so requests is a dependency.
        name="billing_portal_suites",
        cmd=["python", "-m", "pytest", "-q",
             "tests/metadata/test_billing_portal_config.py",
             "tests/test_generate_cci_reference.py",
             "tests/cci_tasks/test_create_invoice_schedulers.py"],
        # pyproject.toml sets [tool.pytest.ini_options], so a collection change there must select
        # this pytest-driven check rather than let it land unexercised.
        triggers=["cumulusci.yml", "scripts/ai/generate_cci_reference.py",
                  "unpackaged/post_billing_portal/",
                  "tests/metadata/test_billing_portal_config.py",
                  "tests/test_generate_cci_reference.py", "pyproject.toml",
                  "tasks/rlm_billing.py", "tasks/soql_utils.py",
                  "datasets/sfdmu/qb/en-US/qb-billing/InvoiceSchedulers.json",
                  "tests/cci_tasks/test_create_invoice_schedulers.py",
                  "tests/_harness.py", "tests/conftest.py"],
        deps=["pytest", "PyYAML", "requests"], gating=True,
    ),
    dict(
        # scripts/ux/ (UX assembly + drift tooling): pytest-style, so run through pytest. It
        # assembles the real templates/ and runs writeback against a temp copy of them, so a
        # template or flag change selects it too; sf is stubbed, so no org is needed. It also
        # checks that the tracked post_ux manifest is one a clean checkout can deploy.
        name="ux_tool_suite",
        cmd=["python", "-m", "pytest", "-q", "tests/ux/test_ux_tool.py"],
        triggers=["scripts/ux/", "templates/", "tasks/rlm_ux_assembly.py", "cumulusci.yml",
                  "tasks/soql_utils.py",  # rlm_ux_assembly's deploy option (todo 488)
                  "tests/ux/test_ux_tool.py", "tests/_harness.py", "tests/conftest.py",
                  "pyproject.toml", "unpackaged/post_ux/",
                  # the suite checks templates name none of these outside patches gated on their flag
                  "unpackaged/post_utils/", "unpackaged/post_approvals/", "unpackaged/post_docgen/",
                  # and that the manufacturing permission set shows the tab the app patch adds
                  "unpackaged/post_manufacturing_core/permissionsets/"],
        deps=["pytest", "PyYAML"], gating=True,
    ),
    dict(
        name="lwc_jest",
        cmd=["python", "scripts/ai/run_lwc_jest.py"],
        # Any path with an `lwc` directory segment, at any depth: components live under every
        # `unpackaged/<bundle>/lwc/`, and matching the segment (not a typed prefix list, not the
        # directories on disk) also selects a nested layout and a deleted bundle. Plus everything
        # that decides how Jest runs, resolves `c/` imports (sfdx-project.json's package
        # directories) or installs.
        segments=["lwc"],
        triggers=["jest.config.js", "package.json", "package-lock.json", "sfdx-project.json",
                  ".nvmrc", "scripts/ai/run_lwc_jest.py",
                  # Test environments a suite names in its docblock (browser time zone, todo 435).
                  "tests/jest/"],
        deps=[], node_deps=["node_modules/.bin/sfdx-lwc-jest"], gating=True,
    ),
]

# Suites that need nothing but the standard library, run as one check. Enumerated rather
# than globbed: a new suite with an unmet dependency would otherwise join a stdlib check
# and fail it for a reason that has nothing to do with the change. `unlisted_suites()`
# reports anything in tests/ that no check claims, so adding one is not silently ignored.
STDLIB_SUITES = [
    "tests/metadata/test_add_product_sentences.py",
    "tests/test_agent_launch_checks.py",
    "tests/cci_tasks/test_agents_common.py",
    "tests/robot_resources/test_analytics_setup_helper.py",
    "tests/metadata/test_billing_flow_copies.py",
    "tests/metadata/test_billing_ledger_rules.py",
    "tests/metadata/test_bsg_modal_dates_source.py",
    "tests/ux/test_build_billing_ui_module.py",
    "tests/build_stamp/test_build_info_metadata.py",
    "tests/build_stamp/test_rlm_stamp_commit.py",
    "tests/test_build_quote_ramp_args.py",
    "tests/test_build_skills_zip.py",
    "tests/metadata/test_collection_plan_page_fields.py",
    "tests/metadata/test_collections_dashboard_access.py",
    "tests/toolchain/test_check_node_ca.py",
    "tests/test_check_permission_set_dependencies.py",
    "tests/test_check_private_refs.py",
    "tests/test_check_mirror_safety.py",
    "tests/test_check_docs_entry_paths.py",
    "tests/test_check_helper_imports.py",
    "tests/test_check_script_contract.py",
    "tests/test_check_release_refs.py",
    "tests/test_check_rule_quotes.py",
    "tests/test_check_skill_coverage.py",
    "tests/test_check_skill_packaging.py",
    "tests/test_check_skill_size.py",
    "tests/test_check_skill_staleness.py",
    "tests/test_check_sfdmu_layering.py",
    "tests/sfdmu/test_sfdmu_lookup_links.py",
    "tests/skills/sfdmu-data-plans/test_sfdmu_product_view.py",
    "tests/metadata/test_mfg_billing_names.py",
    "tests/metadata/test_mfg_flow_faults.py",
    "tests/metadata/test_mfg_component_names.py",
    "tests/metadata/test_mfg_model_values.py",
    "tests/test_amend_past_date_confirm.py",
    "tests/test_new_quote_flow.py",
    "tests/test_asset_lifecycle_flows.py",
    "tests/skills/product-catalog-loading/test_check_classification_attrs.py",
    "tests/test_managed_assets_refusal.py",
    "tests/test_claude_hooks.py",
    "tests/skills/constraint-models/test_cml_tool.py",
    "tests/test_commit_signatures.py",
    "tests/cci_tasks/test_configure_product_discovery_settings.py",
    "tests/cci_tasks/test_configure_revenue_settings_guard.py",
    "tests/skills/context-service/test_context_apply.py",
    "tests/skills/context-service/test_context_delete.py",
    "tests/skills/context-service/test_context_filter_script.py",
    "tests/skills/context-service/test_context_payload.py",
    "tests/skills/context-service/test_context_plan_validator.py",
    "tests/skills/context-service/test_context_runtime.py",
    "tests/sfdmu/test_currency_prices.py",
    "tests/sfdmu/test_currency_refresh.py",
    "tests/skills/decision-tables/test_decision_tables_client.py",
    "tests/skills/decision-tables/test_decision_tables_toolkit.py",
    "tests/cci_tasks/test_deploy_expression_sets.py",
    "tests/skills/setup-tiers/test_detect_doors.py",
    "tests/test_df_workshop_replay.py",
    "tests/skills/data-processing-engine/test_dpe_scripts.py",
    "tests/skills/expression-sets/test_expression_sets_toolkit.py",
    "tests/cci_tasks/test_fix_document_template_binaries.py",
    "tests/cci_tasks/test_fix_scratch_identity.py",
    "tests/test_generate_skill_manifest.py",
    "tests/test_harness.py",
    "tests/skills/implementation-planning/test_implementation_planning_ledger.py",
    "tests/test_large_stx_favorites.py",
    "tests/cci_tasks/test_manage_expression_sets_constraint_activation.py",
    "tests/cci_tasks/test_manage_expression_sets_filters.py",
    "tests/cci_tasks/test_manage_flows.py",
    "tests/test_mcp_scripts_security.py",
    "tests/test_order_activation_flow.py",
    "tests/test_org_cleanup.py",
    "tests/skills/implementation-planning/test_org_truth.py",
    "tests/script_tools/test_output_root.py",
    "tests/cci_tasks/test_patch_liable_summary_dpe.py",
    "tests/sfdmu/test_post_process_extraction.py",
    "tests/cci_tasks/test_procedure_plan_overlay_activation.py",
    "tests/test_project_memory_schema.py",
    "tests/test_propose_skill_doors.py",
    "tests/test_pr_review.py",
    "tests/test_qb_multicurrency_data.py",
    "tests/test_qb_usage_orchestrate.py",
    "tests/test_qb_usage_report.py",
    "tests/robot_resources/test_record_action_helper.py",
    "tests/test_renewal_bucket_planner.py",
    "tests/test_renewal_quotes_access.py",
    "tests/test_rlm_apex_file.py",
    "tests/cci_tasks/test_rlm_configure_search_index.py",
    "tests/cci_tasks/test_rlm_enable_change_data_capture.py",
    "tests/robot_resources/test_robot_salesforce_api_auth.py",
    "tests/skills/apex-security-hardening/test_run_as_probe.py",
    "tests/script_tools/test_script_soql_literal.py",
    "tests/script_tools/test_sf_rest.py",
    "tests/cci_tasks/test_search_index_readiness.py",
    "tests/setup_ui/test_setup_ui.py",
    "tests/test_setup_workshop_pack.py",
    "tests/sfdmu/test_sfdmu_id_lookups.py",
    "tests/sfdmu/test_sfdmu_csv_line_endings.py",
    "tests/sfdmu/test_sfdmu_conditional_steps.py",
    "tests/script_tools/test_sf_token.py",
    "tests/doc_snapshot/test_snapshot_attribution.py",
    "tests/doc_snapshot/test_snapshot_dev_guide.py",
    "tests/doc_snapshot/test_snapshot_help.py",
    "tests/doc_snapshot/test_snapshot_site_guide.py",
    "tests/test_sync_skill_copies.py",
    "tests/toolchain/test_toolchain_audit.py",
    "tests/skills/robot-testing/test_ui_check.py",
    "tests/toolchain/test_update_toolchain_cci.py",
    "tests/toolchain/test_update_toolchain_node.py",
    "tests/toolchain/test_update_toolchain_setup_ui.py",
    "tests/toolchain/test_update_toolchain_sf.py",
    "tests/cci_tasks/test_validate_keys_targets.py",
    "tests/toolchain/test_validate_setup_chrome.py",
    "tests/toolchain/test_validate_setup_pipx.py",
    "tests/toolchain/test_validate_setup_sf.py",
    "tests/test_verify_backdated_billing.py",
    "tests/script_tools/test_verify_org_state.py",
    "tests/test_workshop_lab_fixtures.py",
]

# Offline like the list above, but they reach a `tasks/` module that imports `requests`, so the
# dependency is declared and installed rather than inherited by luck from another check's transitive
# tree. Kept as a separate list so `STDLIB_SUITES` means what it says.
REQUESTS_SUITES = [
    "tests/cci_tasks/test_approval_email_templates.py",
    "tests/skills/document-generation/test_docgen_context_tooling.py",
    "tests/skills/cci-orchestration/test_empty_recycle_bin.py",
    "tests/test_expression_set_schema.py",
    "tests/cci_tasks/test_rlm_cml_import_failure.py",
    "tests/cci_tasks/test_rlm_cml_validate.py",
    "tests/cci_tasks/test_rlm_community.py",
    "tests/cci_tasks/test_project_api_version.py",
    "tests/cci_tasks/test_repair_pricing_schedules_toggle.py",
    "tests/test_rlm_mcp_configure.py",
    "tests/script_tools/test_sf_cli.py",
    "tests/cci_tasks/test_soql_option_hardening.py",
    "tests/cci_tasks/test_task_log_identifiers.py",
]

# Which check runs which spliced list — named once, read by both `resolve()` (to build the argv) and
# `_claimed_suites()` (to account for it). Two readers of an implicit pairing is how the accounting
# came apart: `resolve` keyed on the check name while the claim unioned both lists unconditionally, so
# a deleted check kept its claim.
SPLICED_SUITES = {
    "stdlib_offline_suites": STDLIB_SUITES,
    "requests_offline_suites": REQUESTS_SUITES,
}

def _claimed_suites():
    """Every suite some check actually runs — read off `CHECKS`, never restated beside it.

    This was a hand-maintained set listing the same paths a second time, and the two lists did not
    have to agree. So deleting a whole check from `CHECKS`, or dropping one path from a check's
    `cmd`, stopped running that suite while discovery still reported "none unclaimed" — the suite
    went silent and the accounting said everything was accounted for. Three separate mutations
    exploited that, and no rule could have caught them: the invariant they broke was one nothing
    stated.

    Derived, the invariant holds by construction. A path stops being claimed at the moment a check
    stops naming it, and `unlisted_suites()` reports it on the next run.
    """
    # The two bulk checks carry `cmd=None` and get their argv spliced in by `resolve()`, so their
    # suites cannot be read off `cmd` like everyone else's. Keyed on the check *name* rather than
    # unioned in unconditionally, because unconditional is the same restatement this function was
    # written to delete: deleting the whole `requests_offline_suites` check left its two suites
    # claimed by nobody running them, discovery printed "none unclaimed", and the guard suite stayed
    # green — the exact accounting lie, surviving inside its own fix.
    claimed = set()
    for check in CHECKS:
        claimed |= set(SPLICED_SUITES.get(check["name"], ()))
    for check in CHECKS:
        for arg in check["cmd"] or ():
            if not arg.startswith("tests/"):
                continue
            # A directory argument to pytest claims the .py files under it, and the claim is
            # matched by prefix, so it needs its separator.
            is_dir = os.path.isdir(os.path.join(REPO_ROOT, arg))
            claimed.add(arg.rstrip("/") + "/" if is_dir else arg)
    return claimed


CLAIMED_SUITES = _claimed_suites()

# Suites deliberately outside the gate, each with the reason. Separate from CLAIMED_SUITES so
# "nothing runs it" and "we decided not to run it" cannot be confused, and so neither can
# happen silently: discovery reports anything in tests/ that appears in neither.
EXCLUDED_SUITES = {
    "tests/setup_ui/test_setup_ui_browser.py": "needs Playwright and its browser (.venv-ui); "
                                      ".github/workflows/setup-ui-browser.yml runs it",
    "tests/test-update-toolchain-recovery.sh": "integration script — installs from PyPI under real pipx (~10 min)",
}


def die(msg):
    print(f"pr_gate: {msg}", file=sys.stderr)
    sys.exit(2)


def unlisted_suites():
    """Suites under tests/ that no check runs and no exclusion covers.

    Walks, rather than listing one directory: a flat listing missed the 30 suites in
    tests/build_harness/ and tests/txn_data_harness/ entirely, so the report said "none
    unclaimed" while editing one of them ran seventeen unrelated suites and passed. Shell
    suites are discovered too — they were previously skipped by the `.py` filter, which
    means the right outcome (not gating an org-requiring script) happened by accident
    instead of by declaration.
    """
    tests_dir = os.path.join(REPO_ROOT, "tests")
    if not os.path.isdir(tests_dir):
        # An absent tests/ is not an empty tests/; saying "none unclaimed" here would be
        # the same lie this function exists to catch.
        return ["tests/ is missing entirely"]
    found = set()
    for root, dirs, names in os.walk(tests_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".pytest_cache")]
        for name in names:
            if not (name.startswith("test_") or name.startswith("test-")):
                continue
            if not name.endswith((".py", ".sh")):
                continue
            found.add(os.path.relpath(os.path.join(root, name), REPO_ROOT))
    # A directory claim covers only the .py files under it, because the checks that claim
    # directories invoke pytest. A shell suite added under tests/build_harness/ would
    # otherwise read as claimed while nothing ran it and no exclusion recorded the decision
    # — the same silent-suite gap this function exists to close, one level down.
    claimed_dirs = tuple(c for c in CLAIMED_SUITES if c.endswith("/"))
    return sorted(f for f in found
                  if f not in CLAIMED_SUITES
                  and f not in EXCLUDED_SUITES
                  and not (f.endswith(".py") and f.startswith(claimed_dirs)))


def changed_files(base):
    """Paths changed against `base`, via the merge base so unrelated base commits do not
    enlarge the selection (the mistake `check_branch_scope.py` documents)."""
    # Three dots, not two: `base...HEAD` diffs from the merge base, so commits that
    # landed on the base after this branch diverged do not enter the selection.
    # --no-renames, because git's rename detection reports only the destination — so
    # moving a plan README *out* of datasets/sfdmu/ would not select the check that
    # notices the plan lost its README. -z, because git quotes and escapes non-ASCII
    # paths ("docs/caf\303\251.md"), and a leading quote matches no trigger prefix.
    diffed = git(["diff", "--no-renames", "-z", "--name-only", f"{base}...HEAD"],
                 f"diff against {base!r}")
    files = [p for p in diffed.split("\0") if p]
    # Uncommitted work counts too, so running this locally before a commit is honest.
    # --untracked-files=all, because the default collapses a wholly new directory to a
    # single `?? docs/` entry — the TOPMOST new directory, not even the leaf. Every
    # file in a new subtree would then be invisible to selection: the `.md` suffix
    # never matches `docs/`, so adding docs/new-guide/page.md with a wrong
    # `step N of <flow>` citation selected nothing while the report said uncommitted
    # work was covered.
    #
    # A failed status is fatal inside git(), not assumed clean: its empty stdout is
    # indistinguishable from a clean tree, so an unreadable index would otherwise drop every
    # uncommitted path from the selection and still exit 0.
    status = git(["status", "--porcelain", "--untracked-files=all", "-z"], "status")
    # -z separates entries with NUL and, for a rename or copy, emits "XY new\0old\0" — both halves
    # are wanted here. Read positionally rather than by guessing: a status entry always begins with
    # two status characters and a space, and R/C are the only ones followed by a bare path entry.
    # Sniffing for a space in the third column instead truncated any old path that happened to have
    # one (`ab cd/x.md` became `cd/x.md`), which both invents a path and loses the real one.
    entries = [e for e in status.split("\0") if e]
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) > 3 and entry[2] == " ":
            files.append(entry[3:])
            if entry[0] in ("R", "C") or entry[1] in ("R", "C"):
                if i < len(entries):
                    files.append(entries[i])
                    i += 1
        else:
            # Not a status entry and not consumed as a rename source: keep it rather than reshape it,
            # since dropping a path here silently narrows the selection.
            files.append(entry)
    return sorted(set(files))


def git(args, purpose, fatal=True, stdin=None):
    """Run git from the repo root and return stdout, or die — never return a verdict. stdout is
    decoded with surrogateescape, so a path or config value that is not UTF-8 survives rather than
    raising; `stdin` (bytes) is fed to git. `fatal=False` returns None instead of dying, on a spawn
    failure or a non-zero exit, for a caller whose answer to a git failure is to fail closed (the
    config guard) rather than to stop the gate and lose its diff; None is never mistaken for an
    empty answer, which is the confusion dying here exists to prevent.

    Centralised after the same two guards had to be added to each call site separately and were
    not: `run()` grew an `OSError` guard while this path kept only `FileNotFoundError`, so a git
    on PATH that cannot be executed (`PermissionError`) still escaped as a traceback, which the
    interpreter reports as exit 1 — a code verdict for an environment failure. Non-zero is fatal
    here too, because every caller reads git's *stdout* as its answer and an empty stdout from a
    failed command is indistinguishable from a clean tree.
    """
    try:
        out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, input=stdin)
    except OSError as exc:
        if not fatal:
            return None
        die(f"could not run git ({purpose}): {exc}")
    if out.returncode != 0 and not fatal:
        return None
    if out.returncode != 0:
        die(f"git {purpose} failed: {out.stderr.decode('utf-8', 'replace').strip()}")
    return out.stdout.decode("utf-8", "surrogateescape")


def selects(check, files):
    if check.get("always") and files:
        return True
    if any(f.startswith(t) for t in check["triggers"] for f in files):
        return True
    if any(f in check.get("exact", ()) for f in files):
        return True
    if any(f.endswith(s) for s in check.get("suffixes", ()) for f in files):
        return True
    # `segments` is for a check keyed on a directory name wherever it sits (`lwc`): a directory
    # segment, so a file merely named `lwc` does not count.
    return any(seg in f.split("/")[:-1] for seg in check.get("segments", ()) for f in files)


def missing_deps(check):
    return missing_python_deps(check) + missing_node_deps(check)


def missing_node_deps(check):
    """Node checks: the runtime and the installed packages, both fatal when absent, exactly as
    a missing pip package is. CI installs them only when --needs-node says a selected check
    wants them, so a wrong answer there shows up here as MISSING-DEP, never as a skip.
    Not something the gate interpreter can supply, so they don't trigger the re-run."""
    missing = []
    if check.get("node_deps"):
        if shutil.which("node") is None:
            missing.append("node (see .nvmrc)")
        missing += [f"{path} (run `npm ci`)" for path in check["node_deps"]
                    if not os.path.exists(os.path.join(REPO_ROOT, path))]
    return missing


def missing_python_deps(check):
    """Pip packages and the interpreter floor."""
    missing = [pkg for pkg in check["deps"]
               if not have_module(DEPS.get(pkg, pkg))]
    need = check.get("min_python")
    if need and sys.version_info[:2] < need:
        missing.append(f"python>={'.'.join(str(n) for n in need)}"
                       f" (running {sys.version_info.major}.{sys.version_info.minor})")
    return missing


_IMPORTABLE = {}


def have_module(name):
    """True when `import name` actually succeeds, in a child so nothing leaks in here."""
    if name not in _IMPORTABLE:
        try:
            proc = subprocess.run([sys.executable, "-c", f"import {name}"],
                                  capture_output=True, timeout=120)
            _IMPORTABLE[name] = proc.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _IMPORTABLE[name] = False
    return _IMPORTABLE[name]


def config_drift(argv, before):
    """(note, fails) for the config change since `before`; a non-failing note goes to CONFIG_NOTES
    instead, since a passing check's output is never printed."""
    note, fails = config_change_note(before, repo_config_bytes())
    if note and not fails:
        CONFIG_NOTES.append(f"{note.strip()} [during: {' '.join(argv)}]")
        return "", False
    return note, fails


def run(cmd):
    """Run one command from the repo root, streaming nothing but returning everything."""
    argv = list(cmd)
    # Both spellings, because the suite's argv whitelist admitted `python3` while this normalised only
    # `python` — so a check spelled that way ran under whatever `python3` resolved to, while its `deps`
    # were probed against `sys.executable` and its `min_python` against this interpreter's version. The
    # guarantee, not the verdict, is what that voided. The whitelist no longer admits `python3`; this
    # keeps the two from disagreeing again if it is ever re-added.
    if argv and argv[0] in ("python", "python3"):
        argv[0] = sys.executable
    config_before = repo_config_bytes()
    started = time.time()
    try:
        # Bounded, so one hung check cannot burn the whole CI job's budget with no output.
        # errors="replace": a check that prints a non-UTF-8 byte still gets its verdict, where strict
        # decoding raised UnicodeDecodeError, a traceback whose exit 1 reads as one.
        # `check_env()`: no inherited GIT_DIR and friends, so a fixture cannot reach this repository.
        proc = subprocess.run(argv, cwd=REPO_ROOT, capture_output=True, text=True, errors="replace",
                              timeout=CHECK_TIMEOUT, env=check_env())
    except subprocess.TimeoutExpired:
        # A timeout stays a check failure, not a tool error: a check that hangs is a property
        # of the change under test, unlike an interpreter that will not start.
        note, _ = config_drift(argv, config_before)
        return 1, f"timed out after {CHECK_TIMEOUT}s: {' '.join(argv)}" + note, time.time() - started
    except OSError as exc:
        die(f"could not run {argv[0]!r}: {exc}")
    # `subprocess` reports a child killed by a signal as *negative* (-9 for SIGKILL). Left negative
    # it loses every ordering comparison against 0, so an OOM-killed suite ranked below a clean one
    # and reported a pass. Normalised here rather than at each caller: a signal kill produced no
    # verdict, which is the definition of a tool error in this file's 0/1/2 contract.
    #
    # This line alone did not deliver that contract, and the sentence above used to imply it did. It
    # fixed the *ranking* — a signal kill no longer sorts below a clean run — while `main()`'s booking
    # loop still sent 1 and 2 down one branch, so the job exited 1 and published a code verdict on a
    # check that never reached one. The contract is kept where the exit code is chosen; the two halves
    # are noted in each other's comments because neither is sufficient alone.
    code = 2 if proc.returncode < 0 else proc.returncode
    out = proc.stdout + proc.stderr
    # A check that rewrites the repository's config is a failure of that check, whatever it
    # printed: the change outlives the run and silently alters every later commit. Another
    # worktree's `[branch]` bookkeeping is the one exception, and config_drift() files it as a note.
    note, fails = config_drift(argv, config_before)
    if fails:
        code = max(code, 1)
        out += note
    return code, out, time.time() - started


def pass_notice(check, out):
    """A passing check's output is dropped, except the part a check names with `pass_notice`:
    it passed, but something the reader should know came with the pass."""
    marker = check.get("pass_notice")
    return "\n".join(l for l in out.splitlines() if marker in l) if marker and marker in out else ""


def run_cci_reference_drift():
    """Regenerate the CCI reference and require the tree to come back clean.

    The generator is the check: it exits 0 whether or not it rewrote anything, so the
    verdict is the git diff afterwards, scoped to what it writes.
    """
    code, out, secs = run(["python", "scripts/ai/generate_cci_reference.py"])
    if code != 0:
        return code, out, secs
    # Scoped to exactly the three files the generator writes. It was scoped to
    # docs/references/ as well, which it never writes and which is hand-authored — so any
    # unrelated edit there failed the check with "commit the regenerated result".
    generated = [f"skills/cci-orchestration/references/{name}"
                 for name in ("tasks-reference.md", "flows-reference.md",
                              "feature-flags.md")]
    # Through git(), which dies on both a spawn failure and a non-zero exit. Here the
    # empty-output-means-clean trap is worse than in changed_files: this status *is* the
    # verdict, so a failed one would read as "no drift" and pass the check.
    drift = git(["status", "--porcelain", "--", *generated], "status for reference drift")
    if drift.strip():
        return 1, (out + "\nRegenerating changed committed files — commit the result:\n"
                   + drift), secs
    return 0, out + "\nno drift", secs


def run_skill_coverage(base):
    """Compare the changed skills with `base`; --all and --changed-files-from give nothing to compare with."""
    if not base:
        return 0, "WARN skill_coverage: no --base given, so nothing was compared", 0.0
    return run(["python", "scripts/ai/check_skill_coverage.py", "--notice", "--base", base])


def resolve(check, base=None):
    if check["name"] == "skill_coverage":
        return lambda: run_skill_coverage(base)
    if check["name"] == "cci_reference_drift":
        return run_cci_reference_drift
    if check["name"] in SPLICED_SUITES:
        suites = SPLICED_SUITES[check["name"]]
        return lambda: run_sequence([["python", s] for s in suites])
    if check["name"] == "yaml_offline_suites":
        return lambda: run_sequence([["python", s] for s in check["cmd"][1:]])
    if check["cmd"] is None:
        # A runtime-expanded check whose branch above was never added would otherwise reach
        # run(None) and raise, aborting the loop before any result printed — and exit 1,
        # reading as a gating failure rather than the tool error it is.
        die(f"{check['name']} has cmd=None and resolve() has no branch for it")
    return lambda: run(check["cmd"])


def run_sequence(cmds):
    """Run every command even after one fails, so a single failure does not hide the rest.

    `worst` means worst: a tool error (2) outranks a verdict failure (1), which outranks success.
    Spelled `worst = worst or code` it kept the *first* non-zero, so a suite that could not run at
    all was reported as a suite that ran and disagreed — the one conflation this script exists to
    prevent everywhere else.
    """
    worst, chunks, total = 0, [], 0.0
    for cmd in cmds:
        code, out, secs = run(cmd)
        total += secs
        # Ranked, not `max()`d: any negative code is normalised to 2 in `run()`, but ranking states
        # the intended order (tool error beats verdict beats clean) instead of relying on 0 < 1 < 2
        # happening to hold for the values that reach here.
        worst = max(worst, code, key=lambda c: (c == 2, c != 0))
        chunks.append(f"$ {' '.join(cmd)}  -> exit {code} ({secs:.1f}s)\n{out}")
    return worst, "\n".join(chunks), total


def reexec_under_gate_interpreter(selected, argv):
    """Replace this process with the gate interpreter when it can run what this one can't.

    Returns (having printed why) when nothing is missing, or when the gate interpreter is
    unusable too, so the caller reports MISSING-DEP as before. Called only from the script
    entry point: the suite drives main() in-process with `missing_deps` patched, and an
    exec there would replace the test runner.
    """
    # Node items are subtracted, not the rest recomputed: the gate interpreter cannot supply Node,
    # and reading through missing_deps keeps this the one function the suite patches.
    if not any(set(missing_deps(c)) - set(missing_node_deps(c)) for c in selected):
        return
    try:
        import gate_python  # stdlib-only sibling; scripts/ai is sys.path[0] when run by path
        python, problems = gate_python.problems(Path(REPO_ROOT))
    except Exception as exc:  # a resolver bug must not take the gate down with it
        print(f"note: could not resolve the gate interpreter ({exc}); running here", flush=True)
        return
    if problems:
        print("note: this interpreter lacks a selected check's dependency, and the gate "
              f"interpreter can't stand in: {'; '.join(problems)}. Set it up per "
              "docs/guides/local-installation.md (Step 6).", flush=True)
        return
    if os.path.abspath(str(python)) == os.path.abspath(sys.executable):
        return
    print(f"note: re-running under the gate interpreter {python}", flush=True)
    try:
        os.execv(str(python), [str(python), os.path.abspath(__file__), *argv, "--no-reexec"])
    except OSError as exc:  # gone or not executable since the probe; never a traceback's exit 1
        print(f"note: could not start {python} ({exc}); running here", flush=True)


def main(reexec=False):
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", help="git ref to diff against (e.g. origin/main)")
    ap.add_argument("--changed-files-from", help="file with one changed path per line")
    ap.add_argument("--all", action="store_true", help="run every check regardless of paths")
    ap.add_argument("--list", action="store_true", help="print the matrix and exit")
    ap.add_argument("--requirements", action="store_true",
                    help="print pip deps the selection needs, one per line, then exit")
    ap.add_argument("--stage", type=int, choices=range(1, STAGE_COUNT + 1), metavar="N",
                    help="with --requirements, print only install stage N (1..%d)" % STAGE_COUNT)
    ap.add_argument("--needs-node", action="store_true",
                    help="print `true` when a selected check needs Node packages, else `false`, then exit")
    ap.add_argument("--no-reexec", action="store_true",
                    help="never re-run under the gate interpreter (the re-run passes this)")
    args = ap.parse_args()
    if args.stage and not args.requirements:
        ap.error("--stage only applies with --requirements")

    if args.list:
        print(f"{'check':26} {'gating':7} {'deps':34} triggers")
        for c in CHECKS:
            selectors = (list(c["triggers"]) + [f"*{s}" for s in c.get("suffixes", ())]
                         + ["/".join(("*", s, "*")) for s in c.get("segments", ())])
            print(f"{c['name']:26} {str(c['gating']):7} "
                  f"{','.join(c['deps']) or '-':34} {', '.join(selectors)}")
        print("\nexcluded from the gate, deliberately:")
        for path, reason in sorted(EXCLUDED_SUITES.items()):
            print(f"  {path:40} {reason}")
        orphans = unlisted_suites()
        print(f"\nsuites no check runs and no exclusion covers: {orphans or 'none'}")
        return 0

    if sum(bool(x) for x in (args.base, args.changed_files_from, args.all)) != 1:
        die("pass exactly one of --base, --changed-files-from, --all")

    if args.all:
        files, selected = None, list(CHECKS)
    else:
        if args.changed_files_from:
            try:
                with open(args.changed_files_from) as f:
                    files = [ln.strip() for ln in f if ln.strip()]
            except OSError as exc:
                die(f"cannot read {args.changed_files_from}: {exc}")
        else:
            files = changed_files(args.base)
        selected = [c for c in CHECKS if selects(c, files)]

    if args.requirements:
        needed = sorted({d for c in selected for d in c["deps"]},
                        key=lambda d: (STAGE.get(d, 1), d))
        emitted = []
        for pkg in needed:
            if args.stage and STAGE.get(pkg, 1) != args.stage:
                continue
            # Co-requirements first: pip installs in order, so the setuptools floor is in
            # place before the package it accompanies.
            for extra in CO_REQUIRES.get(pkg, ()):
                if extra not in emitted:
                    emitted.append(extra)
            emitted.append(PINS.get(pkg, pkg))
        for line in emitted:
            print(line)
        return 0

    if args.needs_node:
        print("true" if any(c.get("node_deps") for c in selected) else "false")
        return 0

    if reexec and not args.no_reexec:
        reexec_under_gate_interpreter(selected, sys.argv[1:])

    orphans = unlisted_suites()
    if files is not None:
        print(f"{len(files)} changed path(s) vs {args.base or 'file'}; "
              f"{len(selected)} of {len(CHECKS)} checks selected\n")

    # `tool_errors` is separate from `failures` because the two mean different things and this script's
    # exit contract turns on the difference. `run()` normalises a signal-killed child to 2 and its
    # comment there calls that "the definition of a tool error in this file's 0/1/2 contract" — but the
    # booking loop below used to send 1 and 2 down the same branch, so an OOM-killed suite was appended
    # to `failures` and published as exit 1: a code verdict on a check that never produced one. Verified
    # before the fix — a runner returning 2 made `main()` return 1. The normalisation achieved its
    # *ranking* purpose (a signal kill no longer sorts below a clean run) and none of its contract
    # purpose, and the comment claimed both.
    results, failures, advisory_failures, tool_errors = [], [], [], []
    CONFIG_NOTES.clear()
    for check in CHECKS:
        if check not in selected:
            results.append((check, "SKIPPED", "", 0.0))
            continue
        missing = missing_deps(check)
        if missing:
            # Gating: a missing dependency is a failure, not a skip. Otherwise a broken
            # install is indistinguishable from a change that needed no checking.
            status = "MISSING-DEP" if check["gating"] else "ADVISORY-DEP"
            results.append((check, status, f"missing: {', '.join(missing)}", 0.0))
            if check["gating"]:
                failures.append(check["name"])
            continue
        code, out, secs = resolve(check, args.base)()
        if code == 0:
            results.append((check, "PASS", pass_notice(check, out), secs))
        elif code == 2:
            # No verdict, so not a failure. A gating check that could not run makes the whole gate a
            # tool error (exit 2); an *advisory* one does not, because an advisory check exists
            # precisely so that nothing it reports can block a merge, and turning its broken
            # environment into the one exit code that blocks would invert that. It is still printed
            # and still named in the summary, so it cannot pass silently either way.
            status = "ERROR" if check["gating"] else "ADVISORY-ERROR"
            results.append((check, status, out, secs))
            (tool_errors if check["gating"] else advisory_failures).append(check["name"])
        elif check["gating"]:
            results.append((check, "FAIL", out, secs))
            failures.append(check["name"])
        else:
            results.append((check, "ADVISORY", out, secs))
            advisory_failures.append(check["name"])

    width = max(len(c["name"]) for c in CHECKS)
    print("=" * 78)
    for check, status, _, secs in results:
        timing = f"{secs:5.1f}s" if secs else "      "
        note = "" if status != "SKIPPED" else "  (nothing it covers changed)"
        if status in ("ADVISORY", "ADVISORY-DEP"):
            note = f"  ({check['note']})"
        print(f"[{status:11}] {check['name']:{width}} {timing}{note}")
    print("=" * 78)

    for check, status, out, _ in results:
        # Every non-passing check gets a section, including one that failed silently:
        # "[FAIL]" with no detail anywhere is indistinguishable from a reporting bug.
        if status == "PASS" and out:
            print(f"\n----- {check['name']} (PASS, notice) -----\n{out.rstrip()}")
        if status in ("FAIL", "ERROR", "MISSING-DEP", "ADVISORY", "ADVISORY-ERROR",
                      "ADVISORY-DEP"):
            body = out.rstrip() or "(the check produced no output)"
            # A gating failure is echoed whole — it has to be diagnosable from the log
            # alone. An advisory one is informational, and the SFDMU validator prints a
            # ~280-line report every run, so it is truncated to its HEAD (where the summary
            # and the Critical counts are) rather than allowed to bury
            # the failures above it.
            if not check["gating"]:
                lines = body.split("\n")
                if len(lines) > ADVISORY_HEAD:
                    body = ("\n".join(lines[:ADVISORY_HEAD])
                            + f"\n({len(lines) - ADVISORY_HEAD} later line(s) elided; run "
                              f"the check directly for the full report)")
            print(f"\n----- {check['name']} ({status}) -----\n{body}")

    for note in CONFIG_NOTES:
        print(f"\n{note.rstrip()}")

    if orphans:
        print(f"\n[FAIL       ] suites no check runs: {', '.join(orphans)}\n"
              "              add each to a check in CHECKS, or to EXCLUDED_SUITES with a "
              "reason — an unrun suite is not a passing suite")
        failures.append("unlisted_suites")

    # Every check appears in exactly one bucket and the buckets sum to len(CHECKS).
    # MISSING-DEP previously fell out of both counts, so a reader reconciling "11 executed,
    # 0 skipped" against 12 checks found one unaccounted for — the shape this file exists
    # to eliminate.
    # A check killed by a signal *ran* — it just produced no verdict — so it belongs in `executed`,
    # not in a fourth bucket. Leaving it out of all three broke the assert below, which is the
    # accounting this block exists to keep honest.
    executed = sum(1 for _, s, _, _ in results
                   if s in ("PASS", "FAIL", "ERROR", "ADVISORY", "ADVISORY-ERROR"))
    skipped = sum(1 for _, s, _, _ in results if s == "SKIPPED")
    blocked = sum(1 for _, s, _, _ in results if s in ("MISSING-DEP", "ADVISORY-DEP"))
    assert executed + skipped + blocked == len(CHECKS), "a check fell out of the summary"
    # Three disjoint buckets that sum to the total, then failures in their own sentence. `failed` is
    # not a bucket: it overlaps all three (a gating check blocked on a missing dependency is both), and
    # `unlisted_suites` is in it without being a check at all. Listed as a fourth peer it read as a
    # fourth bucket — `6 + 7 + 1 + 1` against 14 checks, one too many. Attached with "of which" it read
    # as a subset of the *nearest* bucket, which produced the flat contradiction
    # "0 blocked on a missing dependency, of which 1 failed". Both spellings were trying to avoid a
    # second sentence; the second sentence is the fix.
    print(f"\n{len(CHECKS)} checks: {executed} executed, {skipped} skipped, "
          f"{blocked} blocked on a missing dependency."
          + (f" {len(failures)} failed (a count across those buckets, not a fourth one)"
             if failures else " Nothing failed.")
          + (f" {len(advisory_failures)} advisory failure(s): "
             f"{', '.join(advisory_failures)}" if advisory_failures else "")
          + (f" {len(tool_errors)} produced no verdict: {', '.join(tool_errors)}"
             if tool_errors else ""))
    # Two verdicts live only in pr-checks.yml, as steps of their own: each needs a PR number and the
    # GitHub API. Said on every run, so a local green is not read as covering them.
    print("Not run here: branch scope and commit signatures need a PR number, so CI runs them as "
          "their own steps. Before merging: python scripts/ai/check_branch_scope.py --pr <n>. "
          "Signatures are GitHub's verdict on pushed commits, so after pushing: "
          "python scripts/ai/check_commit_signatures.py --pr <n>.")

    # Before `failures`, and deliberately: a run with both a real failure and a check that could not
    # run is not a clean verdict on the change, so the tool error is the honest answer. Reporting exit 1
    # there would tell a reader the gate reached a conclusion it did not reach.
    if tool_errors:
        print(f"\nNO VERDICT: {', '.join(tool_errors)}\n"
              "These checks did not run to completion — a signal kill (OOM is the usual cause) or an "
              "interpreter that could not start. Exit 2 says so: this is not a verdict on the change, "
              f"and it is not the same answer as a failure."
              + (f" Also failing: {', '.join(failures)}." if failures else ""))
        return 2
    if failures:
        print(f"\nFAILED: {', '.join(failures)}")
        return 1
    print("\nAll selected gating checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(reexec=True))
