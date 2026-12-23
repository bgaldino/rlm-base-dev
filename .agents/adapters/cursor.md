# Cursor Adapter

Cursor reads this repository's skills through directory links, and its
file-pattern rule files directly.

## Instruction mapping

- **Discovery coverage:** the skills live in `skills/`. `.cursor/skills` is one directory
  link to it (kept for this release, removed in the next), and `.agents/skills/` and
  `.claude/skills/` hold a link per skill, so Cursor may scan more than one root. The Cursor
  desktop app (3.35.4, checked 2026-12-22, after the skills moved) lists each repository skill
  once, and an entry opened through `.cursor/skills`. The Cursor Agent CLI's discovery is unchecked. Use the canonical catalog paths if needed. See the
  [discovery guide](../../docs/guides/agent-skill-discovery.md).
- **Outside a clone:** the zip and the installer carry the skill files alone, not yet verified
  in Cursor. See the [install guide](../../docs/guides/agent-skill-discovery.md).
- **Primary instructions:** read and obey repo-root `AGENTS.md` as the canonical
  safety and project contract.
- **Task-specific skills:** use `skills/**` as plain Markdown skill
  files. They are reusable by all tools.
- **File-specific guidance:** `.cursor/rules/*.mdc` files are Cursor-specific
  auto-injection rules for matching file patterns.
- **Cross-repo discovery:** use `.claude/skill-manifest.yml` and
  `scripts/ai/skill_manifest.py` when resolving cross-repo skills or grounding
  artifacts.
- **Automated PR reviews:** drive review threads to **zero unresolved** using
  `python scripts/ai/pr_review.py` (`status` / `handle` / `verify`), per
  `AGENTS.md` §"Responding to Automated PR Reviews".

## Authoritative files

1. `AGENTS.md`
2. Relevant `skills/**` files
3. Relevant `.cursor/rules/*.mdc` files
4. `.claude/skill-manifest.yml` for cross-repo skill resolution

Cursor rule auto-injection adds convenience, but it does not make `.cursor/rules/`
more authoritative than `AGENTS.md`.
