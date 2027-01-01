# Cursor Adapter

Cursor reads this repository's skills through directory links, and its
file-pattern rule files directly.

## Instruction mapping

- **Discovery coverage:** the skills live in `skills/`. `.agents/skills/` and
  `.claude/skills/` hold a link per skill, and Cursor may scan both. The Cursor desktop app
  (3.35.4, checked 2026-12-23) lists each repository skill once; the entry opened came
  from `.claude/skills/`, and one read-only invocation (`/toolchain verify`) worked. The Cursor Agent CLI found the skills in the same folder and opened one by itself. Use the canonical catalog paths if needed. See the
  [discovery guide](../../docs/guides/agent-skill-discovery.md).
- **Outside a clone:** the zip and the installer carry the skill files alone, not yet verified
  in Cursor. See the [install guide](../../docs/guides/agent-skill-discovery.md).
- **Primary instructions:** read and obey repo-root `AGENTS.md` as the canonical
  safety and project contract.
- **Task-specific skills:** use `skills/**` as plain Markdown skill
  files. They are reusable by all tools.
- **File-specific guidance:** Cursor attaches a `.cursor/rules/*.mdc` file when a
  file that matches its pattern is in context. The rule names a skill and quotes a
  few of its lines: open the skill before you edit.
- **Cross-repo discovery:** use `.claude/skill-manifest.yml` and
  `scripts/ai/skill_manifest.py` when resolving cross-repo skills or grounding
  artifacts.
- **Automated PR reviews:** drive review threads to **zero unresolved** using
  `python scripts/ai/pr_review.py` (`status` / `handle` / `verify`), per
  `AGENTS.md` §"Responding to Automated PR Reviews".

## Authoritative files

1. `AGENTS.md`
2. Relevant `skills/**` files
3. `.claude/skill-manifest.yml` for cross-repo skill resolution

A rule holds no guidance of its own, so it is not in this list: what it quotes has the
authority of the page it names.
