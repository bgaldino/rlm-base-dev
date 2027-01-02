# Contributing Guide

Thank you for your interest in contributing to **Revenue Cloud Base
Foundations**. This guide explains how to submit changes using a fork and a
pull request, and what this repository expects before a PR is merged.

> **Repository location.** This project is moving to a Salesforce-owned GitHub
> namespace. The commands below use the repository's current location — if an
> upstream URL no longer resolves, use the **Code → Clone** URL shown on the
> repository page you are reading this from.

## 1. Fork the Repository

To contribute, create your own copy:

1. Open this repository on github.com.
2. Click the **Fork** button in the top-right corner.
3. Select your GitHub account as the destination.
4. GitHub will create your personal fork at
   `https://github.com/<your-username>/<repository-name>`.

## 2. Clone Your Fork

Clone your personal fork:

```sh
git clone https://github.com/<your-username>/<repository-name>.git
cd <repository-name>
```

Add the repository you forked as the upstream remote (the owner and name shown at the
top of your fork, under "forked from"):

```sh
git remote add upstream https://github.com/<upstream-owner>/<repository-name>.git
```

## 3. Set Up Your Environment

Two supported paths — pick one:

- **Containerized (no local toolchain):** `./docker/rlm setup` — see
  [`docker/README.md`](docker/README.md).
- **Local (Homebrew + pyenv + nvm):** follow the
  [local installation guide](docs/guides/local-installation.md#macos-environment-setup-homebrew--pyenv--nvm), then
  [`docs/guides/dev-environment-setup.md`](docs/guides/dev-environment-setup.md)
  for the canonical layered view.

Verify the toolchain before you start (no org required):

```sh
cci task run validate_setup
```

### Sign your commits

`main`, `preview/*` and `release/*` accept only **signed, verified** commits. GitHub checks the
commits on your PR branch when it tests the merge, so unsigned commits there can block it, even a
squash merge. The required `Mechanical checks` job also fails a pull request that contains any
commit GitHub doesn't mark **Verified**, and lists each one with its author and reason. You can
still push unsigned commits to your branch while you work; re-sign them (below) before the PR can
pass. Set this up once, before your first commit.

A commit shows as **Verified** only when its committer email (normally your `user.email`) is a
verified email on your GitHub account, and the signing key is registered on that same account as
a *signing* key. SSH signing (git 2.34+) is the simplest:

```sh
# Use a verified email from GitHub → Settings → Emails. The <id>+<user>@users.noreply.github.com
# address shown there works, and keeps your real email private.
git config --global user.email "<verified-email>"
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/id_ed25519.pub   # any SSH public key of yours
git config --global commit.gpgsign true
```

No SSH key yet? `ssh-keygen -t ed25519 -C "<verified-email>"` creates `~/.ssh/id_ed25519`.

Then register the same key as a **signing key**: GitHub → Settings → SSH and GPG keys →
New SSH key → Key type **Signing Key**. A key added for authentication doesn't count. With the
GitHub CLI:

```sh
gh auth refresh -h github.com -s admin:ssh_signing_key
gh ssh-key add ~/.ssh/id_ed25519.pub --type signing --title "signing"
```

If your key has a passphrase, load it into `ssh-agent` first, or commits made by tools and AI
agents will fail.

- **Scope it if you need to.** If other repositories use a different identity, put the settings in
  a separate file (without `--global`, e.g. `git config --file ~/.gitconfig-rlm …`) and load it for
  one folder from `~/.gitconfig`. The trailing `/` matches everything below the folder, and `/i`
  makes the match case-insensitive, which suits macOS:

  ```ini
  [includeIf "gitdir/i:/path/to/your/repos/"]
  	path = ~/.gitconfig-rlm
  ```
- **Check for a local override.** A value in the repository's own `.git/config` wins over your
  global setting, so a stray `user.email`, `gpg.format` or `commit.gpgsign=false` there quietly breaks
  signing. `git config --list --show-scope | grep -E 'user\.|gpg|signingkey'` shows where each value
  comes from.
- **GPG and S/MIME also work:** see GitHub's
  [commit signature verification](https://docs.github.com/authentication/managing-commit-signature-verification) docs.
- **Commits made in the GitHub web UI** are signed automatically.

Check your setup: after you push, each commit in the PR's **Commits** tab should show
**Verified**. To re-sign commits you already pushed to your branch, in place, without moving it
onto a newer base. Set `base` to your PR's base branch first: replaying from any other branch would
re-sign that branch's commits too and add them to your PR.

```sh
base=main            # or preview/<n>, release/<n>: the branch your PR targets
git fetch upstream
git rebase --exec 'git commit --amend --no-edit --no-verify -S' "$(git merge-base HEAD "upstream/$base")"
git push --force-with-lease origin HEAD
```

The push names `origin` and `HEAD` because a branch pushed without `-u` (step 7) has no upstream, so
a bare `git push --force-with-lease` stops with "has no upstream branch". The lease still checks
against `origin/<branch>`, so it refuses if someone else pushed there meanwhile.

This rewrites your branch as a straight line. If you merged the base branch into it, redo that as a
rebase instead.

## 4. Create a Branch

Create a new branch for your work:

```sh
git checkout -b my-feature-name
```

Use a short, descriptive name. **Never commit or push directly to `main`** —
every change goes through a branch and a pull request.

## 5. Make Your Changes

Before editing, read [`AGENTS.md`](AGENTS.md) — it is the canonical guide for
this repository (and the instruction file every AI coding agent reads). It
carries the safety guards that cause the most review churn when missed:

- Edit `templates/`, never `unpackaged/post_ux/` (auto-generated).
- Keep `force-app/` profiles `classAccesses`-only; layout and app visibility
  live in `templates/profiles/`.
- Do not switch an SFDMU plan from `operation: Upsert` to `Insert` +
  `deleteOldData: true` without explicit maintainer approval — it is
  destructive.
- Never commit real email addresses in `rlm.network-meta.xml`.
- Behavioral Robot Framework changes must be verified against a **live scratch
  org**; `robot --dryrun` is not verification.

Task-specific guidance lives in the skill files indexed in `AGENTS.md`
(`skills/**` — plain markdown, readable by any tool or human).

## 6. Validate Before You Push

Run the checks that apply to what you changed:

```sh
cci task run validate_setup                                # toolchain + repo sanity (no org)
python scripts/ai/generate_cci_reference.py                # after any cumulusci.yml edit — commit the output
python scripts/ai/check_plan_readme_consistency.py         # plan README ↔ export.json/CSVs (expects 0 errors)
python scripts/validate_sfdmu_v5_datasets.py               # SFDMU v5 plan compliance — see the baseline note
python tests/[<area>/]<name>.py                            # suites in tests/ and its area folders — run directly, never via pytest
python -m pytest tests/build_harness tests/txn_data_harness # harness suites — pytest-collected
python scripts/ai/check_mirror_safety.py --base origin/main # no internal-source citations in the files you changed (exit 0)
```

The last one matters for every change, docs included: every tracked file is published to a
public mirror, so a file that cites an internal source fails it. The pre-merge gate
(`scripts/ai/pr_gate.py`) runs the same check, over every file, on every run. Rules and options:
[`scripts/ai/README.md`](scripts/ai/README.md#check_mirror_safetypy).

`pyproject.toml` explains the split: the suites in `tests/*.py` and in its area folders
(`tests/doc_snapshot/`, for example) use a self-contained `check()` aggregator and would
false-pass under pytest, so they are run directly; the harness suites are the pytest-collected
ones. A new suite imports the shared aggregator, `from _harness import Harness` (see
`tests/_harness.py`), rather than writing its own: it reports a raising group, an aborted run,
an empty run and a check after the summary as failures, which hand-rolled copies have each
reported as passes. A suite in an area folder puts `tests/` on `sys.path` first; copy that line
from a suite at the same depth (a suite in `tests/skills/<skill-name>/` is one folder deeper than
one in `tests/<area>/`). This is enforced: `tests/test_harness.py` fails on any suite in
`tests/` or at any depth in its folders (the pytest-collected and data folders apart) that
neither imports `Harness` from `_harness` nor hands itself to a test framework (`pytest.main`,
or `unittest.main` for a unittest TestCase suite).
A suite of plain `assert` tests ends with `sys.exit(harness.run_tests(globals()))`. The build-harness suite needs
`pip install -r scripts/build_harness/tui/requirements.txt`, and txn-data-harness
additionally needs `requests` and `PyYAML`.

For LWC work, check the files you touched rather than the whole repo:

```sh
npx eslint <changed-lwc-files>
npx prettier --check <changed-files>
npm test                                                   # Jest suites (`lwc/<component>/__tests__/`)
```

See [lwc-authoring](skills/lwc-authoring/SKILL.md) for component conventions.

Jest suites live in `__tests__/` beside the component and mock its Apex imports. Neither
deploy path ships them: `.forceignore` excludes `**/__tests__/**` from `sf` deploys, and
CumulusCI's package builder skips `lwc/**/__*`. `rlmDecisionTableManager` has the first
suite. It pins the dialog's focus trap, the `_connected` guards in `queueRefresh` and
`poll`, the derived dialog row and error reading. `pr_gate.py` runs every suite as the
`lwc_jest` check whenever a change touches a path under any `lwc/` directory, the Jest config,
`package.json`, `package-lock.json`, `sfdx-project.json` or `.nvmrc`. CI's required
`Mechanical checks` job does the same. Install first with `npm ci --ignore-scripts`, the
command CI runs, under the Node line in `.nvmrc`. Without Node or `node_modules` the check
reports MISSING-DEP, which fails the gate. A skipped or todo test fails it too.

`prettier --check` formats Apex but never compiles or runs it. **Apex changes
need an org**: deploy, then run the tests, then confirm the permission set is
actually sufficient at runtime. See
[apex-authoring](skills/apex-authoring/SKILL.md) for class and test conventions.

```sh
sf project deploy start --target-org <alias>
sf apex run test --target-org <alias> --wait 30
```

`--wait` is not optional here. Without it, Apex tests run asynchronously: the
command immediately returns a test run ID and exits 0, which tells you nothing
about whether anything passed. With it, the command waits and reports results.
If the wait expires, it prints the run ID instead — collect the outcome with
`sf apex get test --test-run-id <id> --target-org <alias>`. (`sf project deploy
start` does wait by default, but on timeout it likewise hands back a job ID;
resume with `sf project deploy resume`.)

A green test run is necessary but not sufficient — it runs as an admin. See the
Validation Checks in
[`skills/apex-security-hardening/SKILL.md`](skills/apex-security-hardening/SKILL.md)
for the read-back and `System.runAs` / persona walk that catch what admin
context hides.

> **Compare against the baseline, don't chase it.** Some repo-wide checks
> already report findings on `main` that predate your change — today that
> includes `npm run lint`, `npm run prettier:verify`, and
> `validate_sfdmu_v5_datasets.py`. Run the check on `main` first and compare,
> so you fix what your change introduced instead of inheriting the backlog.
> Continuous integration gates on the baseline static checks and the automated
> review, not on these commands.

Documentation is part of the change, not a follow-up: when a task, flag, data
plan, or flow changes, update the docs that name it. The change-surface map in
[`skills/doc-consistency/SKILL.md`](skills/doc-consistency/SKILL.md)
lists exactly which docs each kind of change touches.

Then commit:

```sh
git add .
git commit -m "feat(scope): describe your change clearly"
```

This repository uses [Conventional Commits](https://www.conventionalcommits.org/)
— `feat:`, `fix:`, `docs:`, `refactor:`, `chore:`, with an optional scope
(e.g. `fix(flow):`, `docs(decision-tables):`).

## 7. Push Your Branch

```sh
git push origin my-feature-name
```

Name the branch rather than passing `-u`: `-u` writes tracking into the
repository's shared `.git/config`, which every worktree and every
`scripts/ai/pr_gate.py` run reads.

GitHub will display a **Compare & pull request** button.

## 8. Open a Pull Request

Target **base branch `main`**. Work for the next release targets its `preview/<n>`
branch, and a patch for an earlier line targets its `release/<n>` branch — see
*Branch Information* in the [README](README.md) for which release each one carries.

Prefix the PR title with the Conventional Commit type that matches your
commits (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`), and write a
description that covers:

```
### Summary
Brief explanation of what this change adds or improves.

### Changes
- List key changes
- Mention new files or docs
- Describe any refactoring

### Motivation
Why this change is needed or helpful.

### Testing
Which validations you ran (and against which org, if any).

### Notes
Anything reviewers should know or follow up on.
```

Avoid generic titles like "Update" or "Fix."

## 9. Address Review Feedback

Automated reviewers (GitHub Copilot, Codex) and maintainers comment inline.
Every review comment is handled to completion, and each review round ends with
**zero unresolved threads**.

[`REVIEW.md`](REVIEW.md) is the canonical protocol — how a finding is verified,
how a round is closed out, and why a round's fixes are batched into a single
push. Read it before responding to your first review.

To update your PR:

```sh
git add .
git commit -m "fix: address review feedback"
git push origin my-feature-name
```

Your PR updates automatically.

## 10. Keep Your Fork Updated

Start each new branch from the latest upstream `main`. This keeps your work
current without pushing to any `main` branch — which
[`AGENTS.md`](AGENTS.md) prohibits:

```sh
git fetch upstream
git checkout --no-track -b my-next-feature upstream/main
```

`--no-track` keeps the new branch from tracking `upstream/main`: that tracking entry would otherwise
be written into the shared `.git/config`, the same write step 7 avoids.

Nothing in this workflow reads your fork's own `main`, so it can stay as it is.
If you would rather keep it current, use your fork's **Sync fork** button on
GitHub instead of pushing from the command line.

## 11. Merge

A maintainer merges your PR after approval and green checks.

## Summary

- Fork the repo, clone your fork, add the upstream remote.
- Set up the toolchain and run `validate_setup`.
- Set up commit signing: unsigned commits can't merge.
- Create a branch — never commit to `main`.
- Make changes following `AGENTS.md`; update the docs your change touches.
- Run the validations for what you changed.
- Push the branch and open a PR against `main`.
- Drive every review round to zero unresolved threads.
- Branch from `upstream/main` for your next change.

## Code of Conduct

Participation in this project is governed by the
[Salesforce Open Source Community Code of Conduct](CODE_OF_CONDUCT.md).

## Security

Do **not** report security vulnerabilities through public GitHub issues — see
[SECURITY.md](SECURITY.md) for the disclosure process.

## License

By contributing, you agree that your contributions will be licensed under the
[Apache License 2.0](LICENSE.txt) that covers this project.
