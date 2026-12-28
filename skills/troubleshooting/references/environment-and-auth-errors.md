# Shell, CumulusCI token and scratch-org identity errors

Part of the `troubleshooting` skill ([`SKILL.md`](../SKILL.md)). Read this when `sf` or `node` is missing in a non-interactive shell, an org
alias is not found, `cci` reports an expired session on a healthy org, a scratch-only `sf` command refuses a scratch org, CumulusCI needs
another Python, or Chrome or ChromeDriver breaks a Robot step. The rest of the `validate_setup` fix table is in `SKILL.md`.

## `sf` or `node` not found in IDE / CI

**Cause:** `~/.zshenv` doesn't load nvm or put pyenv on PATH. Non-interactive
shells (IDE tasks, CI runners, Claude Code's Bash tool) don't source `~/.zshrc`.

**Fix:** Merge the `~/.zshenv` template's Homebrew, NVM and pyenv blocks from
`docs/guides/dev-environment-setup.md` §2, in its order: the NVM block finds
Homebrew's nvm through `brew`, which a non-login shell has only from the Homebrew
block (`~/.zshrc` needs only the nvm completion lines). Don't add an `nvm.sh`
source line of your own to `~/.zshrc` or `~/.zshenv`: without `--no-use`, nvm's
auto-use runs in every shell, and a line in both files loads nvm twice in an
interactive shell.

---

## Node.js not found: why the script and not `nvm install`

When nvm already has a Node, `scripts/bash/update-toolchain.sh` installs the new Node and `sf` under it, then sets nvm's
default to the exact version. A standalone `nvm install` first can move a floating default to a Node without `sf`. The
script lists other npm globals and does not move them.

---

## "Org not found" or "auth failed" errors

CCI and `sf` CLI maintain **separate org registries** with different aliases.

| Tool | Alias Format | Example |
|------|-------------|---------|
| `cci` (`--org`) | Short alias | `beta` |
| `sf` (`--target-org`) | Project-prefixed | `rlm-base__beta` |
| `sf` (`--target-org`) | Username (of an org `sf` is logged in to) | `test-abc123@example.com` |

**Common mistakes:**
- Using CCI alias `beta` with `sf` CLI → **fails** (use `rlm-base__beta`)
- Using SF CLI alias `rlm-base__beta` with `cci` → **fails** (use `beta`)
- Using `org_config.access_token` as `--target-org` → **fails** + leaks secret

**In Python tasks:** Always use `self.org_config.username` for `sf` CLI
calls. Use `self.org_config.access_token` + `.instance_url` only for
direct REST API calls via `requests`.

```bash
# Find the right identifier
cci org list              # shows CCI aliases
sf org list               # shows sf aliases (rlm-base__* prefix)
sf org display --target-org rlm-base__beta   # shows username, instance URL
```

Do not use `cci org info` for this check: when the scratch org behind the alias has expired or was never
created, it creates a new, unbuilt one under that alias. `sf org display` needs an alias or username that `sf org list` shows. An org
added with `cci org connect` is logged in to CCI only; `cci org list` shows its username, and `sf` needs its own login to that org.

---

## `INVALID_AUTH_HEADER` / "Expired session" on a healthy scratch org

**Symptom:** every `cci` command that touches an org fails with
`INVALID_AUTH_HEADER` (or "Expired session"), even on a brand-new org — but
`sf data query --target-org USERNAME` reaches the same org fine.

**Cause:** CumulusCI 4.10.0 and earlier parse `sf org display` for the access
token, and sf CLI 2.136.8+ (the May 27, 2026 change, forcedotcom/cli#3560) **redacts** it. CCI sends a bogus header.

**Fix:** upgrade CumulusCI to **4.10.1 or later** (`pipx upgrade cumulusci`, then
`pipx runpip cumulusci install -r robot/requirements.txt`, since CCI's own pins
downgrade selenium), which falls back to `sf org auth show-access-token`. If your pipx CumulusCI was built on Python 3.10, `pipx upgrade` can't install 4.10.1
(it needs Python 3.11–3.13); rebuild it on a supported interpreter with
`pipx reinstall cumulusci --python "$(pyenv prefix)/bin/python3"`, then
`pipx upgrade cumulusci` (a reinstall keeps the version spec CCI was installed with, such as `cumulusci==4.10.0`) and the same
Robot reinstall, or `scripts/bash/update-toolchain.sh`. On pipx 1.21+, if the upgrade or reinstall fails see
[pipx can't upgrade, reinstall or inject into CumulusCI](../../../docs/guides/dev-environment-setup.md#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci). The repo no longer exports
`SF_TEMP_SHOW_SECRETS` for CumulusCI (`.envrc`, Docker, CI); a few scripts still set it on
their own `sf` calls. Do not set it as a way around the upgrade: `sf` announced October 28, 2026 as
the flag's last day.
**Do not** delete or recreate the org — and never `cci org remove` a scratch org
(it deletes it).
How to remove a personal copy of the flag:
[the same entry in the setup guide](../../../docs/guides/dev-environment-setup.md#invalid_auth_header--expired-session-on-cci-org-info-or-scratch-creation).

---

## `NonScratchOrgError` ("This command works with only scratch orgs")

**Symptom:** a scratch-only SF CLI command — most often `sf org create user`
(the `create_personas_sales_rep_user` task in `prepare_personas`), but also
`sf org generate password` — fails with `NonScratchOrgError` against an org you
created as a scratch org. Common on **Enterprise-Edition / "ent"** shapes
(e.g. `orgs/internal/ent-r1.json`).

**Cause:** an SF CLI bug — EE scratch orgs created via the DevHub API get
`"isScratch": false` written to the local auth file
(`~/.sfdx/<username>.json`) even though they are real scratch orgs (valid
`devHubUsername`, listed under `scratchOrgs` in `sf org list`). The CLI then
refuses scratch-only commands. CCI's own `org_config.scratch` is unaffected, so
**`prepare_rlm_org` self-heals** — `prepare_core` step 1 runs
`fix_scratch_org_identity` before any scratch-only CLI command.

**Fix (standalone, when running CLI commands outside the flow):**

```bash
cci task run fix_scratch_org_identity --org ent-r1   # sets isScratch=true (when false or missing) if devHubUsername is present
```

The task is idempotent (no-op when already correct) and only sets
`isScratch=true` (when it is false or missing) when the auth file has a
`devHubUsername` (so it never mis-tags a real non-scratch org).

---

## Rebuilding CumulusCI on another Python

| Check | Fix |
|-------|-----|
| Python < 3.11 | Install Python 3.12 or 3.13 via `pyenv` (3.11 is the repo floor: CumulusCI 4.10.1 needs `>=3.11,<3.14`). Then rebuild CCI on it: `pipx reinstall cumulusci --python "$(pyenv prefix)/bin/python3"`, then `pipx upgrade cumulusci` (a reinstall keeps the version spec CCI was installed with, such as `cumulusci==4.10.0`), then `pipx runpip cumulusci install -r robot/requirements.txt`. On pipx 1.21+, if either step fails see [pipx can't upgrade, reinstall or inject into CumulusCI](../../../docs/guides/dev-environment-setup.md#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci) |

---

## Chrome and ChromeDriver

| Check | Fix |
|-------|-----|
| Chrome/ChromeDriver versions mismatch, a browser override has no `CHROMEDRIVER_PATH`, or an override path is not executable or does not run cleanly (wrong architecture, nonzero `--version` exit) | Install the matching driver and point `CHROMEDRIVER_PATH` at it, or fix/unset `CHROME_BINARY` / `CHROME_BIN` / `CHROMEDRIVER_PATH` |
| Robot step dies with "Unable to receive message from renderer" on a Setup page (managed workstations) | Chrome for Testing via `CHROME_BINARY` + `CHROMEDRIVER_PATH`; see `docs/guides/local-installation.md` → Chrome for Testing |
| Robot step dies with `StaleElementReferenceException` on an XPath lookup on a Lightning page, on any machine | ChromeDriver 158+ treats LWC synthetic shadow elements as detached. The browser opened without `Allow Synthetic Shadow Element References` (`ChromeOptionsHelper.py`): open it through `Open Browser For Setup` / `Open Browser For E2E`; see `docs/guides/local-installation.md` → Chrome for Testing |
