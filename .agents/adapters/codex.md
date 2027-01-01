# Codex Adapter

Codex should treat the repo-root `AGENTS.md` file as the canonical safety and
project contract for every task in this repository.

## Instruction mapping

- **Native discovery:** `.agents/skills/<name>` links to the canonical skill
  directory. Use `/skills` in Codex CLI, or `$skill-name` (unchecked in `0.179.0`, which lists
  a clone's skills under the plugin's name). See the
  [discovery guide](../../docs/guides/agent-skill-discovery.md) for tested
  versions and the catalog fallback.
- **Outside a clone:** the plugin installs the skills and this repository's scripts (verified in the
  Codex CLI from the GitHub source); the
  zip and the installer carry the skill files alone; the zip was verified in the Codex CLI before the skills
  moved to `skills/`. What has been checked since the move is in the [install guide](../../docs/guides/agent-skill-discovery.md).
- **Primary instructions:** read and obey `AGENTS.md` first.
- **Task-specific skills:** pick a skill by task in the router,
  `skills/README.md` (the `AGENTS.md` Skill Index lists every skill by
  area), then read the relevant `skills/**` Markdown files. These files are tool-neutral.
- **File-specific guidance:** before you edit a file, read the skill that the
  File-Specific Rules table in `skills/README.md` gives for its pattern. The
  `.cursor/rules/*.mdc` files it lists only point Cursor at those skills.
- **Cross-repo discovery:** use `.claude/skill-manifest.yml` and
  `scripts/ai/skill_manifest.py` when a task needs PMOS/Foundation skill or
  artifact resolution.
- **Automated PR reviews:** drive review threads to **zero unresolved** using
  `python scripts/ai/pr_review.py` (`status` / `handle` / `verify`), per
  `AGENTS.md` §"Responding to Automated PR Reviews".

## Authoritative files

1. `AGENTS.md`
2. Relevant `skills/**` files
3. `.claude/skill-manifest.yml` for cross-repo skill resolution

This adapter is only a routing note; it does not override `AGENTS.md`.
