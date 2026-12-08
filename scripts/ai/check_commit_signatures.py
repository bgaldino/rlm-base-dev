#!/usr/bin/env python3
"""Fail a pull request that contains a commit GitHub does not mark Verified.

Anyone may push unsigned commits to a work branch; a pull request must contain only
verified commits before it lands (owner decision, todo 264). The ruleset's signature rule
covers only `main`, `preview/*` and `release/*`; this check is what flags an unsigned commit
on a PR branch. It runs in the required `Mechanical checks` job, as its own workflow step,
because it needs the PR number and the GitHub API.

GitHub's verdict is the source of truth: `commit.verification.verified` and
`commit.verification.reason` from `GET /repos/{owner}/{repo}/pulls/{n}/commits`. A local
`git verify-commit` cannot judge other contributors' keys, so this never verifies locally.

That endpoint lists at most 250 commits. Above that the check exits 2 rather than pass on a
partial list, and it also exits 2 when the commits it fetched do not add up to the PR's own
commit count (the branch moved mid-fetch).

Exit status: 0 every commit verified, 1 at least one is not, 2 usage or tool error -- the
same contract as `check_branch_scope.py`, so a missing `gh` or an API failure is never read
as a verdict.

Examples:
    python scripts/ai/check_commit_signatures.py --pr 547
    python scripts/ai/check_commit_signatures.py --pr 547 --repo bgaldino/rlm-base-dev
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

# GitHub's documented cap for the PR commits endpoint, and its largest page size.
MAX_COMMITS = 250
PAGE_SIZE = 100

# A short hint for the reasons a contributor can act on; any other reason prints as is.
REASON_HINTS = {
    "unsigned": "no signature",
    "unknown_key": "the key is not on the committer's GitHub account as a signing key",
    "no_user": "the committer email belongs to no GitHub account",
    "unverified_email": "the committer email is not verified on the GitHub account",
    "bad_email": "the committer email is not one the signing key's account owns",
    "not_signing_key": "the key is not a signing key",
    "expired_key": "the signing key has expired",
}

# The re-sign commands are CONTRIBUTING.md's ("Sign your commits"), verbatim, with `base` filled in:
# in place from the merge base, so the branch does not move onto a newer base and pick up its
# commits. They assume the fork layout (`upstream` is this repository, `origin` your fork); the
# note says which two lines change without a fork, and the push line is the same either way.
REMEDY = """\
How to fix: every commit in a pull request must show Verified on GitHub.
  1. Set up commit signing once, as CONTRIBUTING.md -> "Sign your commits" describes: a key
     registered on GitHub as a Signing key, and a commit email verified on that same account.
       git config --global user.email "<verified-email>"
       git config --global gpg.format ssh
       git config --global user.signingkey ~/.ssh/id_ed25519.pub   # any SSH public key of yours
       git config --global commit.gpgsign true
  2. Re-sign this PR's commits in place and push your branch (force-pushing a work branch is
     allowed). Each commit keeps its author and is signed by you as its committer:
       base={base}
       git fetch upstream
       git rebase --exec 'git commit --amend --no-edit --no-verify -S' "$(git merge-base HEAD "upstream/$base")"
       git push --force-with-lease origin HEAD
     No fork (you push branches to this repository itself)? Read `origin` for `upstream` on the
     fetch and rebase lines only; the push line stays as it is."""


class ToolError(Exception):
    """A gh invocation failed, or its answer cannot be trusted -- not a finding."""


def gh_json(path):
    """GET `path` from the GitHub API through `gh`, parsed."""
    try:
        proc = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    except OSError as exc:
        raise ToolError(f"could not run 'gh': {exc}") from exc
    if proc.returncode != 0:
        raise ToolError(f"gh api {path} exited {proc.returncode}\n{proc.stderr.strip()}")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise ToolError(f"gh api {path} returned something that is not JSON: {exc}") from exc


def fetch(repo, pr, get=gh_json):
    """Return (base branch name, every commit of the PR), or raise ToolError."""
    info = get(f"repos/{repo}/pulls/{pr}")
    count = info.get("commits")
    if not isinstance(count, int):
        raise ToolError(f"PR {pr}: the API response has no commit count")
    if count > MAX_COMMITS:
        raise ToolError(f"PR {pr} has {count} commits; GitHub lists at most {MAX_COMMITS}, "
                        "so the check cannot see them all and refuses to pass on part of them")
    commits = []
    page = 1
    while len(commits) < count:
        batch = get(f"repos/{repo}/pulls/{pr}/commits?per_page={PAGE_SIZE}&page={page}")
        if not isinstance(batch, list):
            raise ToolError(f"PR {pr}: page {page} of commits is not a list")
        if not batch:
            break
        commits.extend(batch)
        page += 1
    if len(commits) != count:
        raise ToolError(f"PR {pr} reports {count} commits but the API listed {len(commits)}; "
                        "the branch probably moved while this ran")
    return (info.get("base") or {}).get("ref") or "<base>", commits


def unverified(commits):
    """The commits GitHub does not mark verified. A missing verification object counts."""
    return [c for c in commits
            if ((c.get("commit") or {}).get("verification") or {}).get("verified") is not True]


def describe(c):
    commit = c.get("commit") or {}
    name = (commit.get("author") or {}).get("name") or "?"
    login = (c.get("author") or {}).get("login")
    who = f"{name} ({login})" if login and login != name else name
    reason = (commit.get("verification") or {}).get("reason") or "missing"
    hint = REASON_HINTS.get(reason)
    subject = (commit.get("message") or "").splitlines()[:1]
    return (f"  {(c.get('sha') or '?')[:12]}  {who}  reason: {reason}"
            + (f" ({hint})" if hint else "")
            + (f"\n      {subject[0]}" if subject else ""))


def main(argv=None, get=gh_json):
    ap = argparse.ArgumentParser(
        description="Fail a pull request that contains a commit GitHub does not mark Verified.")
    ap.add_argument("--pr", type=int, required=True, help="pull request number")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY") or "{owner}/{repo}",
                    help="owner/name (default: $GITHUB_REPOSITORY, else the checkout's "
                         "repository as gh resolves it)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        # argparse exits 2 on a usage error already; --help exits 0 and stays 0.
        return exc.code if isinstance(exc.code, int) else 2

    try:
        base, commits = fetch(args.repo, args.pr, get)
    except ToolError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2

    bad = unverified(commits)
    if not bad:
        print(f"Commit signatures: all {len(commits)} commit(s) in PR {args.pr} are Verified.")
        return 0
    print(f"Commit signatures: {len(bad)} of {len(commits)} commit(s) in PR {args.pr} "
          "are not Verified by GitHub:")
    for c in bad:
        print(describe(c))
    print()
    print(REMEDY.format(base=base))
    return 1


if __name__ == "__main__":
    sys.exit(main())
