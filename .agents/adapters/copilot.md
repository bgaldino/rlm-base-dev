# GitHub Copilot Adapter

GitHub Copilot should enter the shared instruction stack through the repository's
Copilot instruction file.

## Instruction mapping

- **Native discovery:** compatible Copilot clients can scan `.agents/skills/`
  and `.claude/skills/`, whose entries link to the canonical content. In a clone, the
  Copilot CLI and the Copilot desktop app (a session that runs on the computer) list every
  skill once, and the Copilot CLI has loaded one in a session; loading one in the desktop app, and sessions that run in the cloud, are unchecked. See the
  [discovery guide](../../docs/guides/agent-skill-discovery.md) for versions and the catalog fallback.
- **Outside a clone:** no Copilot plugin ships (per GitHub's documentation, not tried here, its format fixes skills at `skills/`, where they now are; no manifest has been written);
  the zip and the installer carry the skill files alone; the GitHub Copilot CLI's `copilot skill list` listed every skill from each before the skills moved to `skills/` (the guide's verified table has the detail). See the
  [install guide](../../docs/guides/agent-skill-discovery.md).
- **Copilot entry point:** `.github/copilot-instructions.md` points Copilot to
  `AGENTS.md` and summarizes the common entry points.
- **Primary instructions:** `AGENTS.md` is the canonical safety and project
  contract.
- **Task-specific skills:** pick a skill by task in the router,
  `skills/README.md` (the `AGENTS.md` Skill Index lists every skill by
  area), then read the relevant `skills/**` Markdown files. These are tool-neutral.
- **File-specific guidance:** before you edit a file, read the skill that the
  File-Specific Rules table in `skills/README.md` gives for its pattern. The
  `.cursor/rules/*.mdc` files it lists only point Cursor at those skills.
- **Cross-repo discovery:** `.claude/skill-manifest.yml` supports cross-repo
  skill and artifact resolution.
- **Automated PR reviews:** drive review threads to **zero unresolved** using
  `python scripts/ai/pr_review.py` (`status` / `handle` / `verify`), per
  `AGENTS.md` §"Responding to Automated PR Reviews".

## Authoritative files

1. `AGENTS.md`
2. `.github/copilot-instructions.md` as Copilot's adapter pointer
3. Relevant `skills/**` files
4. `.claude/skill-manifest.yml` for cross-repo skill resolution

The Copilot instruction file is an entry point; it does not replace `AGENTS.md`.
