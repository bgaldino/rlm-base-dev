---
name: setup
description: >-
  Get me connected: sign in to a Salesforce org with the sf CLI, install only what is
  missing (the sf CLI, Python, this library), and run one read-only check. Use for /setup, "set me up",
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
  org_needs: "none"
---

# Setup — Connect an Org, Install Only What Is Missing

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI, Python and the repository files (plugin or clone); this skill sets up what is missing. Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

This skill takes a person from nothing to one outcome: **an org connected through the `sf`
CLI, and one read-only check run against it**. You, the agent, run the steps; the person
approves each install and does the signing in. It works on macOS and Linux. At the end the
`workstation` door of [`setup-tiers`](../setup-tiers/SKILL.md) is open, or you have said
which part is still missing and what works without it.

## Quick Rules

1. **Look first, and install nothing that is already there.** If everything is present, the
   whole job is steps 1, 4, 5 and 6.
2. **One step at a time.** Say what you found, propose one step, wait for a yes, run it, check
   again. A yes covers that step only.
3. **Before an install, say four things:** what is installed, from where, where it lands and
   how to remove it. They are in [`installs.md`](references/installs.md). Then run it through your client's
   own approval prompt.
4. **Only the `sf` CLI, Python and this library** (its plugin, or where a client has none, its skill
   files or a clone), and on Linux the one small system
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
| The person gave only the repository's link, and nothing is installed | Yes | [Starting from only a link](#starting-from-only-a-link), then step 1 |
| "What can I do here?" with no wish to change anything | No | `setup-tiers`: it only looks |
| Another skill needs the `workstation` door and it is not open | Yes, if the person agrees | Come back to that skill after |
| Build an org, load data, contribute | No | `toolchain`, or the container in `docker/README.md` of the repository |
| Connect through the Salesforce MCP Server | No | A second route, for an org prepared for it: `mcp-integration/references/salesforce-mcp-server.md` |
| Windows | No | Not covered here. The vendor's install page is `https://developer.salesforce.com/tools/salesforcecli` |

## Starting from only a link

For a session that began with the repository's link: no copy of this library, and perhaps no folder.

If you have no shell, or run in the cloud and not on the person's computer, install nothing: it would not
reach their computer, and the sign-in needs their browser. Read and plan from the skills on the web, and say so.

1. **A folder to work in.** If the session has no folder, or is in a temporary one, the home folder or an
   install folder, ask the person which folder to use. Offer to make a new one, and make it after a yes.
   If their app chooses the folder, have them open it there. Run every command from it: the scripts write
   their files to the current folder.
2. **A copy of this library.** Without one, do step 2 below first, then add it, after a yes, the way
   `installs.md` says: [the plugin](references/installs.md#this-librarys-plugin) in Claude Code or Codex,
   [the skill files or a clone](references/installs.md#this-library-in-another-client) in another client. On a managed computer install nothing, and read the skills on the web.
3. **Go on from the new copy, in this session.** Open its `skills/setup/SKILL.md` by its full path and
   start at step 1. You cannot start the skill by name yet: a skill installed during a session is not in
   that session's list ([when it will be](references/installs.md)). If no copy was added (the person said no, a
   managed computer, no Git), go on from the web at step 1, with the hand checks in place of the detector, and do not
   propose it again.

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

With Python and these skills on disk, run `setup-tiers`' detector by its full path from the person's own
folder; without either, do the [hand checks](../setup-tiers/SKILL.md#hand-checks-when-python-is-not-available):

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
| The repository's files missing ("only the skill files are installed") | Step 2, then step 3, which proposes the plugin, or a clone in a client without one |
| No unexpired org returned | Step 4 |
| `sf org list` failed or timed out | Step 4, "the list failed". A failed list says nothing about sign-ins |

### 2. Is this a managed workstation?

Ask only when something must be installed. On macOS, `profiles status -type enrollment` shows it:
`MDM enrollment: Yes` means managed. Also ask, and on Linux only ask: "Is this computer managed by
your company's IT?"

If it is, stop installing. Say what is missing, and hand off to
[`managed-workstations.md`](../toolchain/references/managed-workstations.md) and the company's own software
catalog or IT desk. Come back to step 1 when it is installed. Signing in (step 4) needs no install, so
it can go on if `sf` is already there. The plugin counts as an install too: it downloads code.

### 3. Install what is missing

Read [`installs.md`](references/installs.md) and take the **first route that fits**, one install at a time:

| Missing | Route |
|---|---|
| `sf` | npm, if a recent enough Node.js is there and npm's global folder is writable without `sudo` |
| `sf`, macOS | Salesforce's `.pkg` installer: the person clicks through it and types their Mac password |
| `sf`, Linux, or macOS with no admin rights | Salesforce's TAR file into `~/cli/sf`: no admin rights, one folder |
| Python, macOS | The python.org installer, with "Shell profile updater" unticked |
| Python, Linux | The distribution's package. The person runs it, because it needs `sudo` |
| Repository files, in Claude Code or Codex | This library's plugin, if it is not installed yet, there is no clone, and Git works |
| Repository files, in another client | A clone, only if the person wants the skills that run scripts, has none yet, and Git works. Otherwise go on, and name the gap in step 6 |

The detector finds the repository's files in a plugin copy and in a clone: never propose the plugin there.
In Claude Code and Codex a clone is only for people who want to build
orgs: propose it only then, through [`toolchain`](../toolchain/SKILL.md).

No admin rights and no Python: do not look for another way in. Go on without it, and say in step 6
that skills which run Python scripts will not work yet.

Docker being installed does not change the route ([why](references/installs.md#why-a-container-is-not-offered)).

If your client's sandbox or approval prompt blocks the install, stop and give the person the
exact command for their own terminal. After each install, run step 1 again. An install is done
when `sf --version` (or `python3 --version`) prints a version, or the detector finds the repository's
files, not when the installer says so.

### 4. Connect the org

**See what is already signed in.** This prints aliases and expiry marks only, grouped by kind:

```sh
out=$(sf org list --all --json --skip-connection-status 2>/dev/null); rc=$?
if [ "$rc" -eq 0 ]; then printf '%s\n' "$out" | grep -E '^ {4}"[a-zA-Z]+": \[|"(alias|isExpired)":'
else echo "sf org list failed: $rc"; fi
```

Keep `--all`. One org can appear in more than one group. Each `isExpired` mark belongs to the alias on the line
directly above it; a mark with no alias above it is an org with no alias
([how to tell, and what the list leaves out](references/connect-troubleshooting.md#reading-the-list)). An empty or partial list
is not proof: if the org they want is not listed, ask the person to run `sf org list --all` in their own terminal and
look before you propose signing in.

- **It is listed and not expired:** confirm the alias with them and go to step 5.
- **It is marked `"isExpired": true`:** a scratch org that has ended. It cannot be reopened. Ask for
  another org.
- **The person sees it, but with no alias, or the list failed:** do not sign in on a guess. Read
  [`connect-troubleshooting.md`](references/connect-troubleshooting.md#the-list-does-not-settle-it) first.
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

**If it fails or does not finish**, read [what each error means](references/connect-troubleshooting.md#the-sign-in-fails)
before you run it again: `LightningDomain`, `AuthTimeoutError`, `CannotOpenBrowserError`, port 1717 in use, a sandbox
block, or a browser page saying the app is blocked or needs approval.

### 5. Run the read-only check, and say which org it is

**The check** is one query. It proves the sign-in works and tells you which kind of org this is:

```sh
sf data query --target-org <alias> --result-format csv --query "SELECT IsSandbox, OrganizationType, TrialExpirationDate FROM Organization"
```

Salesforce's own plugin may add a "skills-first" advisory. It blocks nothing here; carry on.
Read the answer in this order and take the first line that fits:

| Answer | It is |
|---|---|
| `IsSandbox` is `true` | A sandbox |
| `TrialExpirationDate` has a date | An org that expires: a scratch, trial or demo org |
| `OrganizationType` is `Developer Edition` | A developer org |
| Anything else | **Treat it as production** |

`IsSandbox` alone is not enough: a scratch org answered `false`, with an expiry date
[Measured: 2026-12-23, 264, enterprise scratch]. The last line is cautious on purpose: a
long-lived demo org can land there, and the person can say so.

Say it plainly, with how you can tell: "Connected to `<alias>`. This is a **production** org: it is
not a sandbox and has no expiry date. I will only read from it unless you ask for a change."

If the query fails, read the error, and then [what to do for each kind](references/connect-troubleshooting.md#the-check-fails),
before you act on it. Only a refused sign-in is a reason to sign in again; a network, proxy or certificate error is not.
Report an error without any username, org id or URL.

**Then the scripts.** With Python and the repository's files, show that they work together too. This
is the [`decision-tables`](../decision-tables/SKILL.md) skill's list, and it only reads:

```sh
python3 <repository root>/skills/decision-tables/scripts/list_decision_tables.py --target-org <alias> | head -1
```

It prints a count, such as `42 decision table(s), 8 usageType(s):`. `(no decision tables found)` also
means the scripts work. If it fails while the query above worked, the connection is fine:
[report it](references/connect-troubleshooting.md#the-scripts-check-fails), and do not change permissions to get past it.

Without Python or the files, leave this out and say so. The query was the check.

### 6. Finish

Run the detector (or hand checks) once more, then tell the person, briefly:

1. The org: its alias, what kind it is and how you know.
2. What was installed, or "nothing", and how to remove it.
3. The check you ran and what it returned.
4. What they can do now: skills whose Needs line stops at the CLI, Python and the repository's files
   (see [`setup-tiers`](../setup-tiers/SKILL.md) → Reporting). Offer one read-only first task.
   Before a skill with an **Org needs** line, run its `references/org-needs.md` queries. Asked what this org
   supports: with Python and a clone or plugin, `python3 <repository root>/scripts/report_org_needs.py check --target-org <alias>`;
   else those queries. No such line: unchecked, unless `org_needs: "none"`.
5. Anything still missing, and what that rules out. After an install of this library, when its
   skills will be in the list (`references/installs.md`).
6. What the `build` door would add: creating and building orgs, loading data and running `cci`
   tasks. If they want that, go on with [`toolchain`](../toolchain/SKILL.md). It installs much
   more: ask first.

## When Salesforce's own plugin is installed

**When the `salesforce-development` plugin is installed, read [`salesforce-plugin.md`](references/salesforce-plugin.md) first.** In short:

- **It can check, install and update `sf`.** Its scan contacts the default org, if one is set, and can print
  that org's name: find out first, and ask.
- **A managed computer still stops every install** (step 2). The plugin has no such stop.
- **Sign in with step 4's command.** The plugin's own `login` is the person's to choose, after you say what it
  puts into the session.
- **Tell the person once** that in Claude Code it blocks some raw `sf` commands. Do not change that setting.
- **When it is not installed**, do not install it unasked. In step 6 you may name it; that page says how.

## Sub-files

- [`installs.md`](references/installs.md): read before proposing any install: each route's commands, what it puts
  on the computer, how to remove it, and PATH after a TAR install.
- [`connect-troubleshooting.md`](references/connect-troubleshooting.md): read when step 4 or 5 does not go as written: a
  failed list, an org with no alias, a sign-in that fails, a query or script that fails.
- [`salesforce-plugin.md`](references/salesforce-plugin.md): read when Salesforce's own `salesforce-development`
  plugin is installed. Which part it does, what its scan contacts and writes, and the commands it blocks.

## Examples

Two more, on proposing an install, are in [`installs.md`](references/installs.md#examples).

**Everything is there.** The detector says `workstation` is `yes`. "You have the CLI, Python and the
files, so there is nothing to install. Which of these orgs do you want to use?" Then steps 5 and 6.

**A company laptop.** `sf` is missing and `MDM enrollment: Yes`. "This computer is managed, so I will
not install anything. Your IT desk or software catalog is the way to get the Salesforce CLI." Stop.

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
`python scripts/ai/check_skill_packaging.py` and `python tests/skills/setup-tiers/test_detect_doors.py`, and run any changed
install command in a clean container, never on your own workstation.
