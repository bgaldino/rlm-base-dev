# Claude Code Adapter

Claude Code should use the repository's shared instruction stack rather than a
separate Claude-only contract.

## Instruction mapping

- **Native discovery:** `.claude/skills/<name>` links to the canonical skill
  directory. Invoke `/skill-name` with project skills enabled. See the
  [discovery guide](../../docs/guides/agent-skill-discovery.md) for tested
  versions and the catalog fallback.
- **Outside a clone:** the plugin installs the skills and this repository's scripts (verified
  from the GitHub source); the zip and the installer carry the skill
  files alone; the zip was verified in Claude Code before the skills moved to `skills/`. What has been
  checked since the move is in the [install guide](../../docs/guides/agent-skill-discovery.md).
- **Primary instructions:** `CLAUDE.md` is a symlink to `AGENTS.md`;
  `AGENTS.md` is the authoritative root contract — edit only `AGENTS.md`.
- **Task-specific skills:** pick a skill by task in the router,
  `skills/README.md` (the `AGENTS.md` Skill Index lists every skill by
  area), then read the applicable `skills/**` Markdown files. The skills are tool-neutral.
- **File-specific guidance:** before you edit a file, read the skill that the
  File-Specific Rules table in `skills/README.md` gives for its pattern. The
  `.cursor/rules/*.mdc` files it lists only point Cursor at those skills.
- **Cross-repo discovery:** `.claude/skill-manifest.yml` is the manifest for
  resolving shared skills and artifacts across Foundations and related repos.
- **Automated PR reviews:** drive review threads to **zero unresolved** using
  `python scripts/ai/pr_review.py` (`status` / `handle` / `verify`) — or the
  `/pr-review <pr>` slash command — per `AGENTS.md` §"Responding to Automated PR
  Reviews".

## Authoritative files

1. `AGENTS.md` (authoritative); `CLAUDE.md` is the symlink entry point for Claude Code
2. Relevant `skills/**` files
3. `.claude/skill-manifest.yml` for cross-repo skill resolution

This adapter is only a routing note; it does not override `AGENTS.md`.
