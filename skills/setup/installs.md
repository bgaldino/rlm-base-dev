# What Each Install Is

Sub-file of [`SKILL.md`](SKILL.md), for its step 3. For each install: check that it fits, tell the
person the "Say" line, and run it only after a yes.

Vendor pages, all read 2026-12-23: Salesforce's
[install](https://developer.salesforce.com/docs/platform/sfdx-setup/guide/sfdx-setup-install-cli.html)
and [uninstall](https://developer.salesforce.com/docs/platform/sfdx-setup/guide/sfdx-setup-uninstall.html)
guides, and Python's guides for [macOS](https://docs.python.org/3/using/mac.html) and
[Linux](https://docs.python.org/3/using/unix.html). What was run, and what was only read, is
[at the end](#what-was-run).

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
password in the installer's window. Deleting those three removes it."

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

## Python on macOS

**Fits when** the person can type an administrator password. Any Python 3.9 or later is enough for the
scripts this skill runs, so do not replace one that is there.

**Say:** "This is Python's own installer from python.org, about 80 MB. It puts Python in
`/Library/Frameworks/Python.framework`, two small apps in `/Applications/Python 3.x`, and links in
`/usr/local/bin`. macOS asks for your password in its window. One option in it, **Shell profile
updater**, edits your shell file: choose **Customize** and untick it. Deleting those three things
removes Python."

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

It brings the repository's files: the scripts, docs and data that many skills use. It is the least
disruptive way to get them, and to get later updates.

**Fits when** all of these hold:

- You are running in Claude Code or Codex. Our plugin exists for those two only.
- The detector says "only the skill files are installed".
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
`rlm-base`, and the plugin. It brings skills and files; no hooks and no servers. Two commands
and deleting one folder remove it."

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

**After it.** A new session lists the skills under the plugin's name, as
`revenue-cloud-foundations:<skill>`. To finish now, use the new copy by its full path: `installPath`
in `claude plugin list --json`, or the "Installed plugin root" that Codex printed. The older skills-only copy is
still there, so each skill is listed twice. Say so, and offer to remove that copy the way it was added.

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

**Other clients** (Cursor, GitHub Copilot and the rest): no plugin of ours. `npx skills add
bgaldino/rlm-base-dev` adds the skill files only, which this person already has. Go on without the
repository's files, and say that skills whose steps run its scripts can be read but not run.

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
| Plugin, Claude Code 2.1.353 | Install, the detector from the installed copy (it finds the files), removal: macOS in a separate signed-out profile, and Debian. With no Git the first command fails | The `/plugin` commands typed in a session; a session after the install |
| Plugin, Codex CLI 0.179.0 | The same | A session after the install |
