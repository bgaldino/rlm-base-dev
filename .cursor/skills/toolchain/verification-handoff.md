# Verifying the Toolchain Across Workstations

Use this when a toolchain or setup-guide change has to be proven on more than one
machine, for example a maintainer's other workstations or a contributor's laptop,
before the change counts as done. Every workstation runs the same read-only
procedure against the same commit and returns one report. The change is verified
when every listed workstation has reported a pass.

## Before you hand it out

1. **Pin the commit.** Normally that's the merge commit on `main`. To test a change
   that could break machines (for example `update-toolchain.sh`) *before* it lands,
   pin the PR's head SHA instead and say so in the brief. Only do that when the
   code is trusted: the audit runs repository code (`validate_setup`,
   `gate_python.py`, `.envrc`, `update-toolchain.sh` if agreed, and the agent hooks
   and instructions an agent loads from the checkout, this file included), and
   that code can read anything the workstation's user can. A branch in the canonical
   repository that a maintainer wrote or has reviewed in full is trusted. **Never
   run another person's fork PR head on a workstation that holds credentials.** Verify it after
   merge, or in a disposable environment with no secrets.
2. **List the workstations and their kind:** **plain** (no IT management) or
   **managed** (see [`managed-workstations.md`](managed-workstations.md)). Cover both
   kinds when the change touches shell setup, certificates or PATH.
3. **Decide what each machine proves:** the full audit, or a named subset, and
   whether the owner agrees to run `update-toolchain.sh` (step 5 below).
4. **Choose where reports go.** A private place (a maintainer tracker, or a direct
   message) can take full reports. A public issue gets only the redacted form (see
   *Report*).

## Procedure (each workstation)

Pasting into an interactive zsh? Run `setopt interactivecomments` first: zsh
treats `#` as a command otherwise, which breaks lines with comments.

1. **Start clean.** In the main checkout, `git status --short` must be empty. If it
   isn't, ask the owner. Never commit their work (it could land on `main`) or
   discard it. With their OK, set it aside, untracked files included:
   ```bash
   git stash push -u -m toolchain-verify
   ```
2. **Fetch the canonical repository.** That's `upstream` on a fork (CONTRIBUTING.md),
   otherwise `origin`. Confirm the printed URL is the canonical repository
   (`bgaldino/rlm-base-dev`, or its current location per CONTRIBUTING.md) before
   going on. On a fork clone without an `upstream` remote, this prints the fork:
   stop and add `upstream` first, since everything below trusts this remote.
   ```bash
   remote=$(git remote | grep -x upstream || echo origin)
   # The URL is shown with any user:password@ or token@ redacted.
   echo "canonical remote: $remote -> $(git remote get-url "$remote" | sed -E 's#(://)[^/@]+@#\1<redacted>@#g')"
   git fetch "$remote"
   # A canonical-repo branch is in that fetch. Don't fetch and run a fork's PR head
   # here (step 1); step 3 refuses it anyway.
   ```
3. **Check out the pinned commit without moving any branch.** Continue to step 4
   only if this prints `OK`. Any `STOP` (exit status 1) ends the procedure: report
   it, and still run `git stash pop` if you set work aside in step 1. A STOP never
   moves HEAD.
   ```bash
   # Only a commit on a branch of the canonical repository is trusted. This asks the
   # remote for its real branch tips (refs/heads/*), so local tracking-ref names
   # can't fool it: fork PR heads fetched under any name (pr/<n>, pull/<n>/head, …)
   # don't count. It doesn't prove review, which is the brief's job.
   sha=<sha>
   # The remote confirmed in step 2:
   remote=$(git remote | grep -x upstream || echo origin)
   if ! git cat-file -e "$sha^{commit}" 2>/dev/null; then
     echo "STOP: commit $sha isn't here. Re-fetch (step 2) or check the SHA." >&2; false
   else
     ok=""
     for tip in $(git ls-remote --heads "$remote" | cut -f1); do
       git merge-base --is-ancestor "$sha" "$tip" 2>/dev/null && { ok=1; break; }
     done
     if [ -n "$ok" ] && git switch -q --detach "$sha" \
        && [ "$(git rev-parse HEAD)" = "$(git rev-parse "$sha^{commit}")" ]; then
       echo "OK: at the pinned commit, which is on a canonical branch"
       direnv status | grep 'Found RC allowed'; true
     else
       echo "STOP: $sha isn't on a canonical branch, the remote couldn't be reached, or the switch failed. Don't continue." >&2; false
     fi
   fi
   ```
   direnv approves `.envrc` by its content, so if the pinned commit changed it, it
   is now blocked (`allowed` isn't 0) and the audit's direnv, Python and PATH checks
   would fail for that reason alone. Show the owner `git diff @{-1} HEAD -- .envrc`
   and run `direnv allow` only with their OK.

   When you're done: `git switch -` returns to the previous branch (re-check
   `direnv status` the same way), and `git stash pop` restores anything set aside
   in step 1.
4. **Open a new terminal outside the repo, then `cd` in.** Run the read-only audit
   and read each result against its row in [`workstation-audit.md`](workstation-audit.md):
   ```bash
   python3 scripts/ai/toolchain_audit.py --all
   ```
   Run nothing from the audit's tables: they hold what to expect and where each fix
   is documented, not commands. On a **plain** workstation that needs no corporate CA
   you may skip audit §6 (`--section 1` through `--section 5` instead of `--all`),
   and say so. On a managed workstation always run it; it can be n.a. only when
   audit §6's own conditions for that hold.
5. **Only if the owner explicitly agrees,** run `update-toolchain.sh`, then repeat
   the audit from a new terminal as in step 4: the script can't change the PATH of
   the terminal that ran it. It upgrades the whole machine. When the owner runs it, use a standalone
   terminal app rather than an IDE's integrated terminal: an agent can read the
   integrated one, including anything typed at a prompt. Prove it left the shell
   files alone:
   ```bash
   shasum ~/.zshenv ~/.zprofile ~/.zshrc 2>/dev/null > /tmp/rc.before
   scripts/bash/update-toolchain.sh
   shasum ~/.zshenv ~/.zprofile ~/.zshrc 2>/dev/null | diff /tmp/rc.before - && echo "rc files unchanged"
   ```
6. **Change nothing else.** Anything that fails goes in the report with the guide
   section that covers it. The owner decides on fixes.

## Rolling out a Node major-line change

After a PR that moves `.nvmrc` to a new major merges, every workstation needs the
new line before its repo shells work again. Until then `.envrc` warns that
`.nvmrc`'s Node isn't installed and leaves the old one on PATH, and
`validate_setup` fails it as below the pinned line.

- `.envrc` doesn't change for a Node bump, so no `direnv allow` is needed.
- With the owner's OK, run `update-toolchain.sh` once (procedure step 5). It installs
  the new line, carries `sf` and the other npm globals over from the old Node and,
  once they are all found under the new one, moves nvm's `default` alias to its
  exact version. It pins `default` to the old Node's exact version before
  installing, so if the carry-over fails, or the run is stopped part-way, new
  shells keep `sf`. The rerun finds the new line already installed and carries
  nothing into it (packages reach a new Node automatically only when the script
  installs it): install what it lacks there, as the notice names, and the run after
  that moves `default`. Don't `nvm install` the new line by hand first, for the
  same reason. A `default` that resolves to
  `system` is the owner's choice and is never written: a failed carry-over then
  says the packages are still under the old Node, and, when the old one is older,
  later runs name what the new one lacks. Never run `nvm alias default <new>` by hand
  before the PR merges: `default` and `.nvmrc` must move together.
- Then open a new terminal outside the repo and `cd` in, as in procedure step 4:
  `update-toolchain.sh` can't change the PATH of the terminal that ran it, so an
  audit there can still report the old line. Run the audit's §3 (`--section 3`).
  `node`, `nvm-default` and `node-nested-shell` must all name the new line, except
  that `nvm-default` names `system` where the owner chose it (a pass; the update
  script leaves it alone).
- The old line can be uninstalled (`nvm uninstall <version>`) once nothing still
  uses it. First check that no other global package or `corepack enable` shim
  (`pnpm`, `pnpx`) exists only under it. Apps that capture PATH when they launch,
  such as a desktop client running MCP servers through `npx`, keep pointing at a
  removed Node until they restart.
- The published Docker image picks up the new `NODE_MAJOR` on its next weekly
  rebuild from `main`, or on a manual run of the publish workflow.

## Report (one per workstation)

```text
Workstation: <label>   Kind: plain | managed   Date: <YYYY-MM-DD>   Commit: <short SHA>
Result: PASS | FAIL (<check>) | INCONCLUSIVE (<check>: <reason>)
        (FAIL takes precedence over INCONCLUSIVE; list every fail and inconclusive check;
         n.a. rows don't count against PASS; only PASS verifies)
Network: <managed network / VPN on | off network>

check                          | result | evidence
validate_setup (no auto-fix)   | pass   | Passed <n>; no Failed; warnings: none
gate interpreter               | pass   | <repo>/.venv/bin/python (home: ~/.pyenv/versions/3.13.x/bin), or $RLM_GATE_PYTHON
signing                        | pass   | commit.gpgsign true; <ssh: key file exists, or a literal key; gpg (format unset or openpgp): key set, or gpg's default key; x509: a key gpgsm can use>
python patch (pyenv/CCI/venv)  | pass   | 3.13.x / 3.13.x / 3.13.x (latest known 3.13.x)
pyenv global                   | pass   | 3.13.x (the installed patch), or <a deliberate other choice>; if an older
                               |        | 3.13 patch: the packages --carry-over lists for it
TUI venvs                      | pass   | 3.13.x in each checkout that has one, or none
pipx shared venv               | pass   | on 3.13.x, lib python3.13; every app's pipx_shared.pth matches
openssl@3                      | pass   | Installed (on request); _ssl links openssl@3
node / sf / sfdmu              | pass   | v26.x (nvm; the line in .nvmrc) / 2.x / 5.x (≥ 5.6.4)
nvm default / nested shell     | pass   | default -> v26.x -> v26.x (an exact alias) / nested shell: same node path and nvm dirs as the repo shell
.envrc + .env.local            | pass   | allowed; keys: <names only, or no .env.local>
PATH (cd in from outside)      | pass   | pyenv shim, nvm node
NODE_EXTRA_CA_CERTS            | n.a.   | plain workstation; no corporate CA needed
update-toolchain.sh            | n.a.   | not run (owner declined)

Not checked: <anything skipped and why>
Proposed fixes: <check> → <guide section>
```

**Redact every report:**
- Write home paths as `~`.
- Never include tokens, rc-file contents, `.env.local` values or proxy or registry
  credentials. Key names, "proxy set", and URLs with `user:pass@` redacted are enough.

**For a public place, also:**
- Use a generic label ("maintainer workstation 2", "contributor laptop") rather
  than a hostname.
- Leave out the names of management tools, certificate paths and `/etc/paths.d`
  entries. Describe them generically ("a managed CA block in `~/.zshrc`").

## Briefing another agent or person

Keep the brief short and self-contained:

- What changed (a PR or commit), the pinned SHA, and why it's trusted: merged to
  `main`, or a canonical-repo branch you wrote or reviewed in full.
- Which workstation it is for, and its kind.
- "Follow `.cursor/skills/toolchain/verification-handoff.md` at that commit, return
  the report, and change nothing without asking me."
- What to skip (audit §6, the update-script run), and where to send the report.

Contributors without access to a maintainer's private tracker get the same brief:
the procedure uses only this repository.
