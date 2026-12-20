# Docker path for Windows attendees (draft)

You need only Docker Desktop and a browser. No Salesforce CLI, CumulusCI, Python, or git.

Status key on every step: **tested-on-macOS** means the same docker command ran on macOS and worked; **untested-on-Windows** means nobody has run it on Windows yet. Every step is untested on Windows today.

Use PowerShell (Windows Terminal). Do not use the `./docker/rlm` launcher: it is a bash script.

## 0. Before the workshop (do this at home, not on conference Wi-Fi)

| Step | Status |
|------|--------|
| Install Docker Desktop for Windows (WSL2 backend). Start it. Check with `docker version`. | untested-on-Windows |
| Free disk: about 6 GB. | measured on macOS |
| Pull the image (about 1 GB download, about 5 minutes): `docker pull ghcr.io/bgaldino/rlm-base:latest` | tested-on-macOS (anonymous, no login needed) / untested-on-Windows |

Do not build the image yourself: pull the published image. For a facilitator
verification run, record the digest with
`docker image inspect --format '{{index .RepoDigests 0}}' ghcr.io/bgaldino/rlm-base:latest`.
Use the returned `ghcr.io/bgaldino/rlm-base@sha256:…` reference in place of
`:latest` throughout that run. Before promoting this optional path in prep, run
the browser login and the one-query smoke test on Windows PowerShell with that
exact digest. Record both outcomes; macOS checks do not count as a Windows pass.

## 1. Check the toolchain

```powershell
docker run --rm ghcr.io/bgaldino/rlm-base:latest version
```

You should see node, sf, sfdmu, cci, python, claude and `project rlm-base`.
Status: tested-on-macOS / untested-on-Windows.

## 2. Create your login store

Your logins live in a Docker volume called `rlm-state`. It is created on first use. Every command below mounts it with `-v rlm-state:/home/rlm/.rlm-state`.

Status: tested-on-macOS / untested-on-Windows.

## 3. Connect the training org

**Use individual browser sign-in.** The sign-in link needs port 1717 on your PC.

```powershell
docker run --rm -it -v rlm-state:/home/rlm/.rlm-state `
  -p 127.0.0.1:1717:1718 -p "[::1]:1717:1718" `
  -e RLM_OAUTH_RELAY_PORT=1718 `
  ghcr.io/bgaldino/rlm-base:latest login --alias ws
```

It prints a `https://login.salesforce.com/services/oauth2/authorize?...` link. Open it, sign in with your training-org username and the password you set at first login, and click Allow. The window finishes by itself.
Status: link and port tested-on-macOS; the completed sign-in is **not yet tested on any OS** (needs a human). If it hangs after Allow, or Docker says `[::1]` cannot be bound, drop the `-p "[::1]:1717:1718"` part. If sign-in still fails, use the standard browser track or ask the facilitator. If your org has a My Domain, add `--instance-url https://<your-domain>.my.salesforce.com` after `login`.

Do not export or share an SFDX auth URL or a browser login link. Use only your own
assigned training login.

Check it:

```powershell
docker run --rm -v rlm-state:/home/rlm/.rlm-state ghcr.io/bgaldino/rlm-base:latest orgs
```

Status: tested-on-macOS / untested-on-Windows.

## 4. Verify with one query

Always give the org with `-o` (there is no default for `sf`):

```powershell
docker run --rm -v rlm-state:/home/rlm/.rlm-state ghcr.io/bgaldino/rlm-base:latest `
  sf data query -o ws -q "SELECT StockKeepingUnit, Name, Type FROM Product2 WHERE StockKeepingUnit IN ('QB-COMPLETE','QB-API','QB-API-MGMT')"
```

Expect 3 rows: QB-API, QB-API-MGMT, and QB-COMPLETE (Bundle).
Status: tested-on-macOS / untested-on-Windows. PowerShell quoting of the inner single quotes inside double quotes is untested.

To open the org in your browser, print a login link and open it yourself:

```powershell
docker run --rm -v rlm-state:/home/rlm/.rlm-state ghcr.io/bgaldino/rlm-base:latest open ws
```

Status: tested-on-macOS / untested-on-Windows.

## 5. Use the skills

The image contains the skills library from its build and the repo’s `AGENTS.md`.
Do not infer the image’s skill count from the current source checkout.

**With the bundled agent (needs your own Anthropic API key):**

```powershell
docker run --rm -it -v rlm-state:/home/rlm/.rlm-state -e ANTHROPIC_API_KEY=sk-ant-... `
  ghcr.io/bgaldino/rlm-base:latest assist
```

Without a key it stops with "The AI assistant isn't signed in yet" and tells you what to set.
Status: not-signed-in message tested-on-macOS; a real session not tested.

**With your own agent (Cursor, Claude Code, Codex, Copilot):** you can start with no clone and no build tools. Install the skills with one of the routes in the [discovery guide](../agent-skill-discovery.md) that need no clone, then ask the agent to use the [`setup-tiers`](../../../.cursor/skills/setup-tiers/SKILL.md) skill to see what your setup can run. Each skill's Needs line says what its steps ask for.
Status: no install route has been tried on Windows.

A clone is needed for the next step (working on the repository's files inside the container) and for building an org; make it inside WSL (recommended) with the clone step in [local installation](../local-installation.md#step-5--clone-the-repository), and open the folder in your agent ([discovery guide](../agent-skill-discovery.md#use-a-clone)). In a clone, the skills are found through `.claude/skills/<name>` and `.agents/skills/<name>`. Both are symlinks to `.cursor/skills/<name>`.
Status: links resolve tested-on-macOS. **On Windows**, a native git clone turns them into text files unless Developer Mode is on and you run `git clone -c core.symlinks=true ...`; GitHub's "Download ZIP" of the repository always breaks them. Clone inside WSL, or ask your agent to read `.cursor/skills/README.md` directly (the skill index works without links). untested-on-Windows.

**Work on a clone inside the container** (agent and tools see the same files):

```powershell
docker run --rm -it -v rlm-state:/home/rlm/.rlm-state -v "${PWD}:/work" -e RLM_REPO=/work `
  ghcr.io/bgaldino/rlm-base:latest
```

Status: the `/work` mount tested-on-macOS; PowerShell `${PWD}` on Windows untested.

## 6. When done

```powershell
docker volume rm rlm-state      # removes your saved logins
```

## Known problems to tell attendees

- Do not run a local `docker build` or "Dev Containers: Reopen in Container" for the workshop: the pipx dependency fix landed on 2026-12-07 and the build has not been tested on Windows. Use the pulled image.
- Do not use `./docker/rlm` in Git Bash without `MSYS_NO_PATHCONV=1` and `winpty`.
- Do not run `rlm build`, `rlm deploy` or `prepare_rlm_org` against the training org.
