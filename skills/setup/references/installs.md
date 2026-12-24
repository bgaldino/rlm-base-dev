# What Each Install Is

Sub-file of [`SKILL.md`](../SKILL.md), for its step 3. For each install: check that it fits, tell the
person the "Say" line, and run it only after a yes.

Vendor pages, all read 2026-12-23: Salesforce's
[install](https://developer.salesforce.com/docs/platform/sfdx-setup/guide/sfdx-setup-install-cli.html)
and [uninstall](https://developer.salesforce.com/docs/platform/sfdx-setup/guide/sfdx-setup-uninstall.html)
guides, and Python's guides for [macOS](https://docs.python.org/3/using/mac.html) and
[Linux](https://docs.python.org/3/using/unix.html). What was run, and what was only read, is
[at the end](#what-was-run).

**Missing for you may not be missing for the person.** Your shell may not load everything theirs does. Before you
propose `sf` or Python, ask whether they already have it, and what `command -v sf` (or `command -v python3`)
prints in their own terminal. A path other than macOS's `/usr/bin/python3` stub means it is there: install
nothing, and use that path.

**The CLI sends usage data to Salesforce** by default, and says so the first time it runs. Add that to
the "Say" line, whichever route you take. `sf config set disable-telemetry true --global` turns it
off; it is the person's choice.

## Salesforce CLI with npm

**Fits when** Node.js is already there, new enough, and npm can write its global folder:

```sh
node --version          # 22.20 or later in the 22 line, or 24.5 or later
test -w "$(npm prefix --global)/lib/node_modules" && echo "npm fits"
```

**Say:** "This adds one npm package, `@salesforce/cli`, to the Node.js you already have. It comes from
npm, takes about 340 MB in npm's global folder, and `npm uninstall --global @salesforce/cli` removes it."

```sh
npm install --global @salesforce/cli
```

A warning about install scripts is normal. If npm reports a permission error, do not use `sudo`: take
the next route.

## Salesforce CLI with the macOS installer

**Fits when** the person can type an administrator password on this Mac.

**Say:** "This is Salesforce's own installer, about 80 MB, from developer.salesforce.com. It puts the CLI in
`/usr/local/lib/sf` and links `sf` and `sfdx` in `/usr/local/bin`. macOS asks for your
password in the installer's window. Deleting that `sf` folder and those two links removes it."

```sh
case "$(uname -m)" in arm64) f=sf-arm64.pkg ;; *) f=sf-x64.pkg ;; esac
d="$(mktemp -d)"
curl -fsSL -o "$d/$f" "https://developer.salesforce.com/media/salesforce-cli/sf/channels/stable/$f" \
  && pkgutil --check-signature "$d/$f" | grep -q "Developer ID Installer: salesforce.com" \
  && open "$d/$f"
```

The person finishes it in the window that opens. If no window opens, the download or its signature
check failed: stop and say so. `/usr/local/bin` is on the default macOS PATH, so no shell file changes.

To remove it, the person runs:

```sh
sudo rm -rf /usr/local/lib/sf /usr/local/bin/sf /usr/local/bin/sfdx
```

(The package's own scripts use `/usr/local/lib/sf`; the vendor's uninstall page lists `/usr/local/sf`.)

## Salesforce CLI from the TAR file

**Fits when** the first two do not: Linux, or a Mac without admin rights. If `~/cli/sf` already
exists, stop and ask what it is. If it is left from an attempt of yours that failed partway, say so
and ask before you delete it.

**Say:** "This is Salesforce's own download from developer.salesforce.com, unpacked into one folder,
`~/cli/sf`, about 350 MB. It needs no admin rights. `rm -rf ~/cli/sf` removes it."

```sh
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)  p=darwin-arm64 ;;
  Darwin-x86_64) p=darwin-x64 ;;
  Linux-x86_64)  p=linux-x64 ;;
  Linux-aarch64|Linux-arm64) p=linux-arm64 ;;
  *) p= ;;
esac
[ -n "$p" ] && t="$(mktemp -d)" \
  && curl -fsSL -o "$t/sf.tar.gz" "https://developer.salesforce.com/media/salesforce-cli/sf/channels/stable/sf-$p.tar.gz" \
  && mkdir -p ~/cli/sf && tar -xzf "$t/sf.tar.gz" -C ~/cli/sf --strip-components 1 \
  && rm -r "$t" && ~/cli/sf/bin/sf --version
```

It needs `curl`. Without it, have the person download the same file in their browser and unpack it with the
`mkdir` and `tar` commands above.

**If it says `libatomic.so.1: cannot open shared object file`** (seen on a bare Ubuntu), the system
lacks one small library that the CLI's own Node.js needs. Name it, and give the person the command for
their distribution to run in their own terminal:

- Debian, Ubuntu: `sudo apt-get install libatomic1`
- Fedora, RHEL: `sudo dnf install libatomic`

**PATH.** `sf` is now installed but a new shell cannot find it yet.

- For your own commands in this session, put `export PATH="$HOME/cli/sf/bin:$PATH"` as the first line of
  each command block, the detector's included. It changes that shell only.
- If `~/.local/bin` is already on the person's PATH, offer a link there:
  `ln -s ~/cli/sf/bin/sf ~/.local/bin/sf` (removed with `rm ~/.local/bin/sf`).
- Otherwise give them the vendor's line to add to their own shell file, and do not add it for them:
  `export PATH=~/cli/sf/bin:$PATH`. Until they do, other skills and scripts will not find `sf`.
- In any `sf` command you give the person before that, write `~/cli/sf/bin/sf` in place of `sf`.

## Python on macOS

**Fits when** the person can type an administrator password. Any Python 3.9 or later is enough for the
scripts this skill runs, so do not replace one that is there.

**Say:** "This is Python's own installer from python.org, about 80 MB. It puts Python in
`/Library/Frameworks/Python.framework`, two small apps in `/Applications/Python 3.x`, and links in
`/usr/local/bin`. macOS asks for your password in its window. One option in it, **Shell profile
updater**, edits your shell file: choose **Customize** and untick it. To remove it later, delete
its own version folder, `/Library/Frameworks/Python.framework/Versions/3.x`, `/Applications/Python 3.x`, and
only the links in `/usr/local/bin` that point into that version folder."

Open `https://www.python.org/downloads/macos/` for the person and have them download the latest
stable "macOS 64-bit universal2 installer" and run it. The links in `/usr/local/bin` are enough for
`python3` to be found. Leave Apple's `/usr/bin/python3` alone.

## Python on Linux

Most distributions already have it. If not, it is the distribution's own package, and the person
runs the command, since it needs `sudo`:

- Debian, Ubuntu: `sudo apt-get install python3`
- Fedora, RHEL: `sudo dnf install python3`

**Say:** "This is your distribution's own Python package, installed system-wide." Do not suggest removing
it later: other system tools may come to use it.

## This library's plugin

The commands on this page name one repository, `bgaldino/rlm-base-dev`, and its marketplace, `rlm-base`. If the
person gave you the link to another copy of this library, take both names from that copy's README.

It brings the repository's files: the scripts, docs and data that many skills run or read. It is the least
disruptive way to get them, and to get later updates. The detector looks for them from its own real folder upward,
so it finds them in a plugin copy and in a clone.

**Fits when** all of these hold:

- You are running in Claude Code or Codex. Our plugin exists for those two only.
- The detector says "only the skill files are installed", or there is no copy of this library at all.
- The plugin is not installed yet: `claude plugin list` or `codex plugin list` does not show
  `revenue-cloud-foundations@rlm-base` as installed. If it does, this session loaded an older skills-only
  copy: install nothing. Offer the update commands below, then have the person start a new session with
  `/revenue-cloud-foundations:setup` (in Codex, pick that name in the skill list).
- The person has no clone of `rlm-base-dev`. If they have one, opening the agent in it is enough.
- Git works: `git --version`. On macOS run `xcode-select -p` first, as for Python: without the Command Line Tools
  `git` only opens an install window. With no Git, leave this part missing and say so.

**Say, in Claude Code:** "This adds one plugin, this library itself, from
`github.com/bgaldino/rlm-base-dev`, for your user. It copies the whole repository into
`~/.claude/plugins`, about 380 MB, and adds two entries to `~/.claude/settings.json`: the source, named
`rlm-base`, and the plugin. It brings skills and files; no hooks and no servers. Two commands,
and deleting the folder `~/.claude/plugins/cache/rlm-base`, remove it."

```sh
claude plugin marketplace add bgaldino/rlm-base-dev \
  && claude plugin install revenue-cloud-foundations@rlm-base
```

**Say, in Codex:** the same, with `~/.codex`, about 860 MB, two entries in `~/.codex/config.toml`, and
"two commands remove it".

```sh
codex plugin marketplace add bgaldino/rlm-base-dev \
  && codex plugin add revenue-cloud-foundations@rlm-base
```

If the client's command is not on PATH (a desktop app, an IDE), a Claude Code user can type
`/plugin marketplace add bgaldino/rlm-base-dev` and then
`/plugin install revenue-cloud-foundations@rlm-base` in the session
[Read: 2026-12-23, Claude Code docs].

**After it,** finish in this session with the new copy, by its full path: `installPath` in
`claude plugin list --json`, or the "Installed plugin root" that Codex printed. Read
`skills/setup/SKILL.md` there, and run its scripts from the person's own folder. The skills are not
in this session's list yet, and starting one by name fails:

| Client | The skills are listed, as `revenue-cloud-foundations:<skill>` |
|---|---|
| Claude Code | At once, when the person types `/reload-plugins`. Otherwise in the next session |
| Codex | In a new session. The session that installed it does not list them |

If a skills-only copy was there before, it stays, so each skill is listed twice. Say so, and offer to
remove that copy the way it was added.

**Later updates:** `claude plugin marketplace update rlm-base`, then
`claude plugin update revenue-cloud-foundations@rlm-base`. In Codex, `codex plugin marketplace upgrade rlm-base`.

**To remove it** in Claude Code. The first two commands leave the copy behind, marked for a later
clean-up; the third deletes it now:

```sh
claude plugin uninstall revenue-cloud-foundations@rlm-base
claude plugin marketplace remove rlm-base
rm -rf ~/.claude/plugins/cache/rlm-base
```

In Codex:

```sh
codex plugin remove revenue-cloud-foundations@rlm-base
codex plugin marketplace remove rlm-base
```

## This library in another client

Cursor, GitHub Copilot and the rest have no plugin of ours. There are two routes.

**The skill files.** Fits when the person has none yet, Node.js is 22.20 or later, Git works (check it as
for the plugin: without Git the installer stops), and the folder is empty: `ls -A` prints nothing. The command
below replaces a skill of the same name without asking, in the folders of every client it knows, so never run it
where there are files. If the folder is not empty, ask for a new one.

```sh
npx --yes skills add bgaldino/rlm-base-dev --all -y
```

**Say:** "This downloads the installer from npm, and this library's skill files from
`github.com/bgaldino/rlm-base-dev` into this folder: one folder per skill in `.agents/skills`, links to them in
`.claude/skills`, and `skills-lock.json`. `npx --yes skills remove bgaldino/rlm-base-dev -y`, run in this folder, removes our
skills and leaves any others. The installer sends anonymous usage data unless `DISABLE_TELEMETRY=1` is set."
[Read: 2026-12-23, the installer's README]

A new session lists the skills; in this one, read `.agents/skills/setup/SKILL.md`. Skills whose steps run the
repository's scripts can be read but not run.

**A clone, for the scripts too.** Fits when the person wants the skills that run scripts, has no
clone yet, and Git works. If they have a clone, opening the agent in it is enough. Ask where to put it: a folder that lasts, never a temporary one. The command is in the install guide, under
"A clone for the scripts only":
`https://github.com/bgaldino/rlm-base-dev/blob/main/docs/guides/agent-skill-discovery.md#a-clone-for-the-scripts-only`.

**Say:** "This copies the repository from `github.com/bgaldino/rlm-base-dev`, about 220 MB, into a new folder,
`<folder>/rlm-base-dev`. Deleting that `rlm-base-dev` folder removes it, with anything you saved in it." You run
the command; the person does not have to clone first. Then read `skills/setup/SKILL.md` in the clone. The skills are
listed in a new session opened in the clone's own folder; in this one, read them by path.
The guide says how to update it, and how to bring the history in if the person wants to build orgs later; then
go on with [`toolchain`](../../toolchain/SKILL.md).

## What stays after removing the CLI

The CLI keeps its sign-ins and logs in `~/.sfdx` and `~/.sf`, and its data in `~/.local/share/sf`,
`~/.config/sf`, and `~/.cache/sf` or `~/Library/Caches/sf`. Removing the program leaves them.
Mention it if the person asks to remove everything; deleting `~/.sfdx` and `~/.sf` drops every
stored org sign-in, so it is theirs to do.

## Why a container is not offered

With Docker present and the tools missing, the route is still the one above. A container is not
simpler here:

- An `sf` inside a container does not open the door on the person's computer: the agent and the
  skills' scripts run `sf` where they are. The agent would have to live in the container too.
- `sf org login web` in a container finds no browser and stops, and its return address listens
  only inside the container, so publishing the port is not enough.
- Sign-in was made to work with a port relay and a stand-in browser command that hands over the link
  and **exits at once**. One that stays running makes the sign-in page hang, because the CLI waits for the
  browser command to end before it answers. That was shown against a mock login page only, not a
  Salesforce org [Measured: 2026-12-23, CLI 2.162.7, Docker Desktop on macOS].
- The CLI has no device-code sign-in: its `sf org login` commands are `web`, `jwt`, `access-token` and
  `sfdx-url` [Measured: 2026-12-23, CLI 2.162.7]. The other three need a secret or a sign-in that already exists.

A person who wants everything in a container, the agent and the build tools included, uses the
repository's image:
`https://github.com/bgaldino/rlm-base-dev/blob/main/docker/README.md`.

## What was run

[Measured: 2026-12-23, CLI 2.162.7, clean containers on an arm64 host unless said]

| Install | Run | Only read |
|---|---|---|
| npm | Install, `sf --version`, uninstall (Debian image with Node.js 24.24, a user-owned global folder) | |
| macOS `.pkg` | The commands above on Apple Silicon, up to opening the installer; the package's contents listed | The install itself, the removal, and the Intel package |
| TAR, Linux | Ubuntu 24.04 and Fedora on arm64; on x64 Ubuntu, up to the missing-library error | x64 with the library added |
| TAR, macOS | Apple Silicon, unpacked into a scratch folder and `--version` run | Intel |
| Python, macOS | 3.14 package downloaded and its options listed | The install itself and the removal |
| Python, Linux | `apt-get` on Ubuntu 24.04, `dnf` on Fedora | |
| Plugin, Claude Code 2.1.353 | Install, the detector from the installed copy (it finds the files), removal: macOS in a separate signed-out profile, and Debian. With no Git the first command fails | The `/plugin` commands typed in a session |
| Plugin, Codex CLI 0.179.0 | The same | |
| The session that installs the plugin, and the next one | Both clients on Debian, from an empty folder, with scripted replies in place of a model: the new copy can be read at once; starting the skill by name fails; the detector finds the files and writes nothing. `/reload-plugins` lists the skills in Claude Code; Codex lists them in a new session | What a live model does |
| Skill files, `npx skills` | Debian, Node.js 24, from an empty folder: the skill is unknown in the open Claude Code session and starts in a new or resumed one. With no Git the installer stops. With `-y` it replaced a skill of the same name; `skills remove` took out ours and left another | Any other client |
| Clone, `--depth 1` | Debian: the size, the detector from it, run from the folder above, and `fetch --unshallow` | |

## Examples

**A Mac with nothing, not managed, no Node.js.** "The Salesforce CLI is missing. I would download Salesforce's
own installer from developer.salesforce.com. It puts the CLI in `/usr/local/lib/sf` with links `sf`
and `sfdx` in `/usr/local/bin`, and asks for your Mac password in its own window. To remove it later you delete
that `sf` folder and those two links. The CLI sends usage data to Salesforce unless you turn that off. Shall I download and open it?" After a yes and a working `sf --version`, propose Python the same way.

**A skills-only copy in Claude Code.** `sf`, Python and an org are there; "only the skill files are
installed". `claude plugin list` does not show the plugin, the person has no clone, and Git works. "Many
skills here run scripts that your copy does not have. This library's plugin brings them, and later
updates." Give the "Say" line, and install after a yes.
