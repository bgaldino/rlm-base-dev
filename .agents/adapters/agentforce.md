# Agentforce Adapter

Agentforce should use this repository's shared files as its source of
instructions instead of introducing a parallel guidance stack.

## Instruction mapping

- **Primary instructions:** read repo-root `AGENTS.md` first and treat it as the
  canonical safety and project contract.
- **Task-specific skills:** use `AGENTS.md` to select relevant
  `skills/**` Markdown files. The skills are tool-neutral and are not
  limited to Cursor.
- **File-specific guidance:** before you edit a file, read the skill that the
  File-Specific Rules table in `skills/README.md` gives for its pattern. The
  `.cursor/rules/*.mdc` files it lists only point Cursor at those skills.
- **Cross-repo discovery:** use `.claude/skill-manifest.yml` to understand which
  skills and grounding artifacts are shared across repos.
- **Copilot pointer:** `.github/copilot-instructions.md` is specific to GitHub
  Copilot and should be treated as an adapter, not as a separate authority.
- **Automated PR reviews:** drive review threads to **zero unresolved** using
  `python scripts/ai/pr_review.py` (`status` / `handle` / `verify`), per
  `AGENTS.md` §"Responding to Automated PR Reviews".

## Authoritative files

1. `AGENTS.md`
2. Relevant `skills/**` files
3. `.claude/skill-manifest.yml` for cross-repo skill resolution

This adapter is only a routing note; it does not override `AGENTS.md`.
