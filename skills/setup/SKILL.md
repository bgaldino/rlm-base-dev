---
name: setup
description: >-
  Get me connected: sign in to a Salesforce org with the sf CLI, install only what is
  missing (the sf CLI, Python, this library's plugin), and run one read-only check. Use for /setup, "set me up",
  "connect my org", "install the Salesforce CLI", or when a person who only wants to use
  these skills on an org has no working connection. It asks before every install and never
  asks for a password. To only look at what a setup can run, use setup-tiers; to build
  orgs or install the full toolchain, use toolchain.
metadata:
  area: builds
  title: "Setup"
  router: "Get connected: sign in to an org, install only what is missing, run a read-only check"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Setup — Connect an Org, Install Only What Is Missing

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI, Python and the repository files (plugin or clone); this skill sets up what is missing. Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

This skill takes a person from nothing to one outcome: **an org connected through the `sf`
CLI, and one read-only check run against it**. You, the agent, run the steps; the person
approves each install and does the signing in. It works on macOS and Linux. At the end the
`workstation` door of [`setup-tiers`](../setup-tiers/SKILL.md) is open, or you have said
which part is still missing and what works without it.

It is not the build setup. A person who wants to build orgs goes on to
[`toolchain`](../toolchain/SKILL.md) from the last step.

This skill is local to this library. Salesforce's own sf-skills collection has setup and login
commands of its own; this one exists for what they do not cover: Python, managed computers, this
library's files, and a closing check. When Salesforce's plugin is installed, this skill uses it for the
`sf` part: see [below](#when-salesforces-own-plugin-is-installed).

## Quick Rules

1. **Look first, and install nothing that is already there.** If everything is present, the
   whole job is steps 1, 4, 5 and 6.
2. **One step at a time.** Say what you found, propose one step, wait for a yes, run it, check
   again. A yes covers that step only.
3. **Before an install, say four things:** what is installed, from where, where it lands and
   how to remove it. They are in [`installs.md`](installs.md). Then run it through your client's
   own approval prompt.
4. **Only the `sf` CLI, Python and this library's own plugin**, and on Linux the one small system
   library the CLI may need (`libatomic`). Anything else is another skill's job.
5. **The person types every credential**, in the browser or in the installer's own window. If
   they paste a password, token or auth URL into the chat, do not use it: tell them to change or
   revoke it.
6. **Say which org is connected and whether it is production**, and how you can tell. Stay
   read-only until the person asks for a change.
7. **Name the org by its alias only.** Send output that carries a username, org id or URL to
   `/dev/null`, as the commands below do.

## DO NOT

- **DO NOT** edit `~/.zshrc`, `~/.bashrc` or any other shell file. If a line is needed, give it
  to the person to add.
- **DO NOT** install anything on a managed workstation (step 2), or work around a sandbox, a
  permission prompt or a blocked download.
- **DO NOT** run `sudo` yourself. Give the person the command for their own terminal.
- **DO NOT** install a package manager, Git, Node.js, Docker or CumulusCI from here, or another plugin.
- **DO NOT** sign in, or sign in again, before the person has confirmed the org and agreed.
- **DO NOT** set a default org, sign out of an org, or remove one. Pass `--target-org` each time.
- **DO NOT** print `sf org display`, `sf org list` or `sf org auth` output into the chat.
- **DO NOT** write to the org: no records, deploys, Apex or permission changes.
- **DO NOT** change a guard setting of another plugin, or look for a way around it.

## Entry Conditions

| Situation | Use this skill? | Notes |
|---|---|---|
| "/setup", "set me up", "connect my org" | Yes | Start at step 1 |
| "What can I do here?" with no wish to change anything | No | `setup-tiers`: it only looks |
| Another skill needs the `workstation` door and it is not open | Yes, if the person agrees | Come back to that skill after |
| Build an org, load data, contribute | No | `toolchain`, or the container in `docker/README.md` of the repository |
| Connect through the Salesforce MCP Server | No | A second route, for an org prepared for it: `mcp-integration/salesforce-mcp-server.md` |
| Windows | No | Not covered here. The vendor's install page is `https://developer.salesforce.com/tools/salesforcecli` |

## The steps

### 1. Look

Run these. They change nothing and show no org details.

```sh
uname -sm
command -v sf && sf --version
command -v python3
```

On macOS, `/usr/bin/python3` can be a stub that opens an install window when it is run. If that
is the path you got, run `xcode-select -p` first: if it fails, treat Python as missing and do not
run `python3`.

With Python, run `setup-tiers`' detector by its full path from the person's own folder; without
it, do the [hand checks](../setup-tiers/SKILL.md#hand-checks-when-python-is-not-available):

```sh
python3 <skills folder>/setup-tiers/scripts/detect_doors.py
```

If `salesforce-development:platform-environment-validate` is in your list of skills, Salesforce's own
plugin is installed: use it for the `sf` CLI as [described below](#when-salesforces-own-plugin-is-installed).

Then act on what is missing, in this order:

| Found | Do |
|---|---|
| Nothing missing | Install nothing, and say so. Step 4 |
| `sf` or Python missing | Step 2, then step 3 |
| The repository's files missing ("only the skill files are installed") | Step 2, then step 3, which proposes the plugin where the client has one |
| No unexpired org returned | Step 4 |
| `sf org list` failed or timed out | Step 4, "The list failed". A failed list says nothing about sign-ins |

### 2. Is this a managed workstation?

Ask only when something must be installed. On macOS, `profiles status -type enrollment` shows it:
`MDM enrollment: Yes` means managed. Also ask, and on Linux only ask: "Is this computer managed by
your company's IT?"

If it is, stop installing. Say what is missing, and hand off to
[`managed-workstations.md`](../toolchain/managed-workstations.md) and the company's own software
catalog or IT desk. Come back to step 1 when it is installed. Signing in (step 4) needs no install, so
it can go on if `sf` is already there. The plugin counts as an install too: it downloads code.

### 3. Install what is missing

Read [`installs.md`](installs.md) and take the **first route that fits**, one install at a time:

| Missing | Route |
|---|---|
| `sf` | npm, if a recent enough Node.js is there and npm's global folder is writable without `sudo` |
| `sf`, macOS | Salesforce's `.pkg` installer: the person clicks through it and types their Mac password |
| `sf`, Linux, or macOS with no admin rights | Salesforce's TAR file into `~/cli/sf`: no admin rights, one folder |
| Python, macOS | The python.org installer, with "Shell profile updater" unticked |
| Python, Linux | The distribution's package. The person runs it, because it needs `sudo` |
| Repository files, in Claude Code or Codex | This library's plugin, if it is not installed yet, there is no clone, and Git works |
| Repository files, in another client | Nothing to install: `npx skills add` brings skill files only. Go on, and name the gap in step 6 |

The repository's files are the scripts, docs and data that many skills run or read. The detector
looks for them from its own real folder upward, so it finds them in a plugin copy and in a clone, and
you never propose the plugin there. A clone is for people who want to build orgs: propose it only
then, through [`toolchain`](../toolchain/SKILL.md).

No admin rights and no Python: do not look for another way in. Go on without it, and say in step 6
that skills which run Python scripts will not work yet.

Docker being installed does not change the route. A container is not the simpler choice here;
`installs.md` says why.

If your client's sandbox or its approval prompt blocks the install, stop and give the person the
exact command to run in their own terminal. After each install, run step 1 again. An install is done
when `sf --version` (or `python3 --version`) prints a version, or the detector finds the repository's
files, not when the installer says so.

### 4. Connect the org

**See what is already signed in.** This prints aliases and expiry marks only, grouped by kind:

```sh
out=$(sf org list --all --json --skip-connection-status 2>/dev/null); rc=$?
if [ "$rc" -eq 0 ]; then printf '%s\n' "$out" | grep -E '^ {4}"[a-zA-Z]+": \[|"(alias|isExpired)":'
else echo "sf org list failed: $rc"; fi
```

`--all` matters: without it the CLI leaves out scratch orgs that have ended. One org can appear in more
than one group. Each `isExpired` mark belongs to the alias on the line directly above it. A mark right after a
group's own line, or a second mark in a row, is an org with no alias. Other orgs with no alias do not show at all, and an empty list is not proof
that nothing is signed in (a scratch org is dropped when its dev hub cannot be reached). So if the
org they want is not listed, ask the person to run `sf org list --all` in their own terminal and
look before you propose signing in.

- **It is listed and not expired:** confirm the alias with them and go to step 5.
- **It is marked `"isExpired": true`:** a scratch org that has ended. It cannot be reopened. Ask for
  another org.
- **The person sees it, but with no alias:** it is signed in already. Have them give it one in their own
  terminal, `sf alias set <alias>=<username>`, so the username stays out of the chat. Then step 5.
- **The list failed:** do not sign in on a guess. Have the person run `sf org list --all` in their own
  terminal and tell you the error, without names or addresses. If it works there, your sandbox is what
  stops it: they run the `sf` commands. If it fails there too, treat it like a failed query in step 5.
- **It is not there:** sign in.

**Sign in.** Ask for two things: the org's URL (`https://<name>.my.salesforce.com`, shown in Setup, My
Domain) and a short alias. The browser's address bar often shows `<name>.lightning.force.com`
instead, which the CLI refuses: keep the name and change the ending to `.my.salesforce.com`. A sandbox has its own URL;
`https://login.salesforce.com` and `https://test.salesforce.com` (sandboxes) work where the org
allows them. If this alias is already used for another org, pick a new one. Say that a browser
window will open, that they sign in and choose **Allow** there, and that you never see the password.
When they agree:

```sh
SF_WEB_OAUTH_SERVER_TIMEOUT=300000 sf org login web --alias <alias> --instance-url <org URL> >/dev/null && echo "signed in"
```

It waits up to five minutes (the CLI's own limit is two), so give the command that long, or run it in the
background. The browser must be on the same computer as the CLI: the sign-in comes back to
`localhost:1717`.

| It says | Do |
|---|---|
| `LightningDomain`, "Invalid instance URL" | The address ends in `lightning.force.com`. Change it to `.my.salesforce.com` |
| `AuthTimeoutError` | Nobody finished in the browser in time. Offer to run it again |
| `CannotOpenBrowserError` | No browser here (a remote shell, a container). Run setup on the computer that has the browser |
| Port 1717 in use | Another sign-in is still waiting. Ask the person to finish or close it |
| Blocked by your sandbox | Give the person the command to run in their own terminal |
| The browser says the app is blocked or needs approval | The org's admin has to allow the Salesforce CLI. Stop there |

### 5. Run the read-only check, and say which org it is

**The check** is one query. It is the first live call, so it proves the sign-in works, and it tells
you which kind of org this is:

```sh
sf data query --target-org <alias> --result-format csv --query "SELECT IsSandbox, OrganizationType, TrialExpirationDate FROM Organization"
```

With Salesforce's own plugin installed, a "skills-first" advisory may appear beside it. It blocks
nothing; carry on.

Read the answer in this order and take the first line that fits:

| Answer | It is |
|---|---|
| `IsSandbox` is `true` | A sandbox |
| `TrialExpirationDate` has a date | An org that expires: a scratch, trial or demo org |
| `OrganizationType` is `Developer Edition` | A developer org |
| Anything else | **Treat it as production** |

`IsSandbox` alone is not enough: a scratch org answered `false`, with an expiry date
[Measured: 2026-12-23, 264, enterprise scratch]. The last line is deliberately cautious: some
long-lived demo orgs land there, and the person can tell you so.

Say it plainly, with how you can tell: "Connected to `<alias>`. This is a **production** org: it is
not a sandbox and has no expiry date. I will only read from it unless you ask for a change."

If the query fails, read the error before you act on it:

- **The sign-in is refused** (an expired or invalid token, or no authorization found): offer the
  sign-in of step 4 again, with the same alias and the org's URL.
- **The network, a proxy or a certificate:** signing in again will not help. If your sandbox has no
  network, give the person the command to run in their own terminal. For a certificate error, see
  [`managed-workstations.md`](../toolchain/managed-workstations.md).
- **Anything else** (maintenance, a user with no API access): report it, without any username, org id or URL, and stop.

**Then the scripts.** With Python and the repository's files, show that they work together too. This
is the [`decision-tables`](../decision-tables/SKILL.md) skill's list, and it only reads:

```sh
python3 <repository root>/scripts/decision_tables/list_decision_tables.py --target-org <alias> | head -1
```

It prints a count, such as `42 decision table(s), 8 usageType(s):`. `(no decision tables found)` also
means the scripts work; the org has none, or the user cannot see them. If it fails while the query
above worked, the connection is fine: the org may not have Revenue Cloud, or the user may lack access
to it [inferred]. Report the error the same way, and do not change permissions to get past it.

Without Python or the files, leave this out and say so. The query was the check.

### 6. Finish

Run the detector (or hand checks) once more, then tell the person, briefly:

1. The org: its alias, what kind it is and how you know.
2. What was installed, or "nothing", and how to remove it.
3. The check you ran and what it returned.
4. What they can do now: skills whose Needs line stops at the CLI, Python and the repository's files
   (see [`setup-tiers`](../setup-tiers/SKILL.md) → Reporting). Offer one read-only first task.
5. Anything still missing, and what that rules out. After a plugin install, that a new session uses
   the plugin's copy.
6. What the `build` door would add: creating and building orgs, loading data and running `cci`
   tasks. If they want that, go on with [`toolchain`](../toolchain/SKILL.md). It installs much
   more, so ask first.

## When Salesforce's own plugin is installed

The `salesforce-development` plugin from Salesforce's sf-skills collection checks and updates the `sf` CLI
too. It is installed when `salesforce-development:platform-environment-validate` is in your own list of
skills, in Claude Code and in Codex. Use it for the `sf` part, and do the rest here:

| Part | Who does it |
|---|---|
| Is `sf` there? | Step 1's `sf --version`. Nothing else is needed for setup |
| Is `sf` current and working? | That skill's scan: load it yourself and read its **Salesforce CLI** row. If you cannot load it, ask the person to run the plugin's `setup` command (`/salesforce-development:setup` in Claude Code). Read the note below first |
| Install or update `sf` | Step 2 first: the plugin has no stop for a managed computer. If npm fits by the test in [`installs.md`](installs.md#salesforce-cli-with-npm), let the plugin install it; its command is the same one. If not, take another route of step 3. For an update, use the command it proposes. It asks before each one, and you still give the "Say" line |
| Sign in | The command of step 4. The plugin's own `login` command is the person's to choose: say first that it puts the org's URL, username and org id into the session and may suggest setting a default org. Same alias and URL, then step 5 |
| Python, the repository's files, managed computers, which kind of org, the read-only check | This skill. The plugin covers none of these |

**Its scan contacts the default org**, if one is set, and can print that org's name, which may be a
username. Find out first, without showing it:

```sh
sf config get target-org --json 2>/dev/null | grep -q '"value"' && echo "a default org is set"
```

If one is set, tell the person what the scan does and ask. If they say no, skip the scan. Do not repeat the
name in your reply.

- **Its verdict covers more than you need.** It marks Node.js, npm and Git `critical` when they are
  missing, so it can say the toolchain is not ready when `sf` is fine. Offer only the `sf` item.
- An `sf` that is not the latest release shows as a warning. Offer the update; setup does not need it.
- Its scan writes a few small files to `.sf/` in the current folder. In a Salesforce project folder, one of
  them can hold the default org's name.
- In Claude Code its `login` falls back to `sf org login device-code` where there is no browser. The CLI
  has no such command (2.162.7).

**Tell the person once** that in Claude Code the plugin, by default, blocks some raw `sf` commands until its own
skill for that command has run: `sf data` commands that write, `sf apex run`, `sf project retrieve` and
`sf project generate manifest`. Some skills in this library use them. The setting is its **Skills-first enforcement** option, or the `SF_PLUGIN_SKILLS_FIRST` environment variable.
It is a guard, so changing it is their decision: do not change it or suggest turning it off.

**When it is not installed**, do not install it unasked. In step 6 you may name it as one option for
someone who also develops on Salesforce: it brings many skills, and also hooks, MCP servers and that guard. The
person installs it: `/plugin install salesforce-development@claude-plugins-official` in Claude Code
[Read: 2026-12-23, the plugin's README].

[Measured: 2026-12-23, plugin 2.11.0, containers with no org signed in: the skill is listed in both
clients, the scan's rows with and without `sf`, the two files it wrote there, and the guard's own script on `sf data` and
`sf apex run`. Read, in its source: what the scan does with a default org, the rest of the guard, its
install commands, `setup` and `login`.]

## Sub-files

- [`installs.md`](installs.md): read before proposing any install. The commands for each route, what
  each one puts on the computer, how to remove it, PATH after a TAR install, and why a container
  is not offered.

## Examples

**Everything is there.** The detector says `workstation` is `yes`. "You have the CLI, Python and the
files, so there is nothing to install. Which of these orgs do you want to use?" Then steps 5 and 6.

**A Mac with nothing, not managed, no Node.js.** "The Salesforce CLI is missing. I would download Salesforce's
own installer from developer.salesforce.com. It puts the CLI in `/usr/local/lib/sf` with links `sf`
and `sfdx` in `/usr/local/bin`, and asks for your Mac password in its own window. To remove it later you delete
those. The CLI sends usage data to Salesforce unless you turn that off. Shall I download and open it?" After a yes and a working `sf --version`, propose Python the same way.

**A company laptop.** `sf` is missing and `MDM enrollment: Yes`. "This computer is managed, so I will
not install anything. Your IT desk or software catalog is the way to get the Salesforce CLI." Stop.

**A skills-only copy in Claude Code.** `sf`, Python and an org are there; "only the skill files are
installed". `claude plugin list` does not show the plugin, the person has no clone, and Git works. "Many
skills here run scripts that your copy does not have. This library's plugin brings them, and later
updates." Give the "Say" line, and install after a yes.

**A production org.** The query returns `false,Enterprise Edition,` with no date. Say it is
production, run the read-only check, and wait for the person to ask before anything that writes.

## Validation Checks

Before you say it is done:

- `sf --version` printed a version, and the detector says `workstation` is `yes`, or you named the
  missing part.
- The Organization query of step 5 returned a row for the alias you named.
- The plugin was proposed only where the files were missing, in a client that has plugins.
- You asked before each install and before the sign-in, and named what, from where, where to and
  how to remove it.
- No shell file was changed by you, nothing was written to the org, and no username, id, URL or
  credential is in your reply.

After editing this skill, in a clone: `python scripts/ai/skill_manifest.py --check`,
`python scripts/ai/check_skill_packaging.py` and `python tests/test_detect_doors.py`, and run any changed
install command in a clean container, never on your own workstation.
