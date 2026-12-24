# When Salesforce's Own Plugin Is Installed

Sub-file of [`SKILL.md`](../SKILL.md), whose steps it refers to. Read it when the plugin is installed, or when you
want to name it to the person as an option.

The `salesforce-development` plugin from Salesforce's sf-skills collection checks and updates the `sf` CLI
too. It is installed when `salesforce-development:platform-environment-validate` is in your own list of
skills, in Claude Code and in Codex. That collection has setup and login commands of its own; the `setup` skill
exists for what they do not cover: Python, managed computers, this library's files, and a closing check. Use the
plugin for the `sf` part, and do the rest here:

| Part | Who does it |
|---|---|
| Is `sf` there? | Step 1's `sf --version`. Nothing else is needed for setup |
| Is `sf` current and working? | That skill's scan: load it yourself and read its **Salesforce CLI** row. If you cannot load it, ask the person to run the plugin's `setup` command (`/salesforce-development:setup` in Claude Code). Read the note on the default org below first |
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
It is a guard, so changing it is their decision: do not change it or suggest turning it off. Beside step 5's
query a "skills-first" advisory may appear. It blocks nothing; carry on.

**When it is not installed**, do not install it unasked. In step 6 you may name it as one option for
someone who also develops on Salesforce: it brings many skills, and also hooks, MCP servers and that guard. The
person installs it: `/plugin install salesforce-development@claude-plugins-official` in Claude Code
[Read: 2026-12-23, the plugin's README].

[Measured: 2026-12-23, plugin 2.11.0, containers with no org signed in: the skill is listed in both
clients, the scan's rows with and without `sf`, the two files it wrote there, and the guard's own script on `sf data` and
`sf apex run`. Read, in its source: what the scan does with a default org, the rest of the guard, its
install commands, `setup` and `login`.]
