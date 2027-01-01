---
name: skill-authoring
description: >-
  AI-agent skills in this repository (SKILL.md files): create, update, split, register
  and validate them. Use when editing skill entry points or sub-files, authoring
  discovery metadata, maintaining skill indexes, or checking tool-agnostic consumption
  and Cursor rule parity.
metadata:
  area: maintenance
  title: "Skill Authoring"
  router: "Create, update, register, or test AI-agent skills"
  min_door: "workstation"
  full_doors: "build"
---

# Skill Authoring — Lifecycle and Registration

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: the `sf` CLI or Python, and the repository files a step names (plugin or clone). To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Use this skill when creating, changing, splitting, registering, or testing an
AI-agent skill in this repository. Skills are plain markdown guides that live
under `skills/`, and they must remain consumable
by Cursor, Claude Code, GitHub Copilot, Codex, Windsurf, Aider, and any other
agent that can read repository files.

## Quick Rules

1. **Prefer a skill for detailed, repeatable procedure** — create or update a
   skill when the guidance is task-specific, multi-step, example-heavy, or only
   relevant after an agent has chosen that task.
2. **Keep `AGENTS.md` for universal routing and safety** — update `AGENTS.md`
   only when every agent must see the rule before selecting a skill.
3. **Every top-level skill needs** Quick Rules and Validation Checks. A skill that
   guides writes to an org also sets `writes_org: "true"` in its metadata and gives
   an `### Org read-back` under Validation Checks (see
   [Validation Checks and the org read-back](#validation-checks-and-the-org-read-back)).
   New skills also need DO NOT, Entry Conditions and Examples; existing skills
   gain any they lack incrementally.
4. **Use progressive disclosure** — split sub-files when a skill is approaching
   context bloat, has variant-specific detail, or contains references that only
   some tasks need.
5. **Register new skills everywhere agents discover them** — run
   `python scripts/ai/generate_skill_manifest.py`, which writes the `AGENTS.md` list, the
   router in `skills/README.md` and `.claude/skill-manifest.yml`;
   add matching directory links in `.agents/skills/` and `.claude/skills/`;
   update `.github/copilot-instructions.md` only when Copilot's entry-point
   guidance changes.
6. **Keep a Cursor rule a pointer** — it names a page and quotes up to five
   blocks, each one whole block (a further paragraph under a bullet is another).
   Change block and quote together (`check_rule_quotes.py`).
7. **Test as a non-Cursor reader** — verify an agent can discover the skill from
   `AGENTS.md` / `skills/README.md`, resolve it through the manifest
   when applicable, and use it without Cursor-only assumptions.

## DO NOT

- **DO NOT** duplicate long procedural content across `AGENTS.md`,
  `skills/README.md`, Cursor rules, and skill files. Keep the detailed
  workflow in one skill and point to it.
- **DO NOT** bury safety-critical repository-wide rules only inside a skill. Put
  those rules in `AGENTS.md` so every agent sees them before acting.
- **DO NOT** add sub-files that are not linked from the parent `SKILL.md`; hidden
  files are not discoverable enough for non-Cursor agents.
- **DO NOT** put guidance in a Cursor rule that `AGENTS.md` or a skill does not
  hold: agents in other tools do not read rules.
- **DO NOT** edit `CLAUDE.md`; it is an entry-point pointer/symlink to
  `AGENTS.md` in this repository pattern.
- **DO NOT** register PMOS-facing skills in `.claude/skill-manifest.yml` without
  a clear `purpose`, valid `path`, and explicit `consumed_by_pmos` value.
- **DO NOT** write a procedure around hardcoded instance names — a specific model,
  product, org, expression set or dataset. Teach the mechanism and how to **discover** the
  instances; use real names only as clearly-labelled examples. See below.

---

## Instances vs. mechanism

**Write procedures against a placeholder, and give the reader a way to fill it in**: a query that finds
`<Version>`, the discriminator instead of a list of models, a **Discovery** section near the top. A real
name is never the instruction. It belongs in a clearly-labelled example, a "what this repo ships
today" table (marked as a snapshot that will age, with the discovery command that supersedes it) or
the record of a deliberate, genuinely repo-specific policy decision.

**Scope the claim, too**: "only one X may be active" is not "only one X per family may be active". The do and
don't table and the model to copy are in `structure.md`.

## Entry Conditions

Read this skill before making skill-lifecycle changes, including:

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Create a new `skills/<name>/SKILL.md` | Yes | Give it `metadata` front matter, then run `python scripts/ai/generate_skill_manifest.py`, which writes the manifest entry and both skill indexes. |
| Add a sub-file under an existing skill | Yes | Link it from the parent `SKILL.md`, which is the only place sub-files are registered. Do **not** add it to `AGENTS.md`. |
| Add or change `.cursor/rules/*.mdc` | Yes | Quote the page it names (`cursor-rules-and-consumption.md`). |
| Add one universal safety guard | Usually no | Put universal rules directly in `AGENTS.md`; update a skill only if the detailed workflow changes. |
| Add examples/checklists for one task area | Yes | Prefer skill content over `AGENTS.md` detail. |
| Change cross-repo skill discoverability | Yes | Update `.claude/skill-manifest.yml` and test the resolver. |

## New Skill vs. `AGENTS.md`

**Create a new skill** when it answers a different user question from every existing skill and at least
two of these are true: it applies to a specific task family, not every repository action; it needs
examples, decision tables, validation commands or troubleshooting branches; it would make `AGENTS.md`
longer without helping every agent; agents should load it only after recognizing a task type; it may
grow sub-files, references, scripts or templates.

**Update `AGENTS.md`** for what agents must see before they choose a skill: safety-critical DO NOT rules,
repository-wide conventions, entry-point changes that affect all tools.

**Update an existing skill** when the guidance extends an existing workflow and needs no independent
routing. If it is large or optional, add a linked sub-file.

## Required Sections for Skills

### Discovery metadata

Every top-level `SKILL.md` must start with YAML frontmatter holding `name` and `description`;
sub-files do not need it.

- **`name`**: match the parent directory exactly; 1–64 lowercase letters, digits, or hyphens, with no
  leading, trailing, or consecutive hyphens. Preserve existing names and directories.
- **`description`**: at most 1,024 characters, with the capability and concrete task triggers. Distinguish
  adjacent skills where scopes overlap; keep procedures in the body. **Put what sets the skill apart in the
  first 90 characters**, in a user's words, not "Revenue Cloud" or a list of verbs; keep the other trigger
  words after them.
- Only plain or quoted single-line strings and folded or literal blocks pass the gate (exact limits:
  `front-matter.md`).

### Index metadata

A `metadata` map after `name` and `description` generates the `AGENTS.md` list, the router and each
skill's **Needs** line. `front-matter.md` has an example, each key's values, what the generator
refuses and full rules for doors.

- Every skill: `area` (router section), `title`, `router` (the "I need to..." cell), `min_door` (what a
  person needs to read the skill and plan from it) and `full_doors` (the doors it works fully in). Doors:
  `knowledge` (skill files only), `mcp` (a Salesforce MCP Server connector on a prepared org), `workstation`
  (`sf` CLI or Python, plus repository files), `build` (a full clone with the build toolchain).
- When it applies: `mcp_measured` (date of the live check, required for an `mcp` door), `index_note`,
  `writes_org` (then `org_needs` too), `destructive`, and `version`, required when the manifest entry has a non-empty
  `consumed_by_pmos`: bump MINOR when the guidance changes in substance, MAJOR when you remove or rename
  something a consumer may rely on, PATCH for fixes.
- Double-quote every value except `area`, each on one line. Never edit between generated markers.

**Choosing doors**: `scripts/ai/propose_skill_doors.py` prints a first pass; read the skill to
correct it. `full_doors` is `build` when any step needs `cci`, the build harness or another build-only
tool with no stated alternative; `workstation` when every such step has a stated non-`cci` alternative,
or the skill needs only `sf`, Python or repository files; `knowledge` when it needs none of them. A step
that follows a `build` skill or runs `scripts/ai/pr_gate.py` is a build step unless it names an
alternative; a "see also" pointer is not a step. `build` implies `workstation`: never list both.
Labels never overstate.

### Org needs

Doors say what the workstation must have; `org_needs` says what the org must already hold.
Something is a need when both are true:

1. A command or script of the skill reads or calls it. A prose example is not a need.
2. No step of the skill creates it on the org the skill is used against. A step that runs only
   inside a full build, or only when a build flag is on, does not count as creating it.

A license or feature the skill is about is a need when one query can show it. Applied state and a setting
no query shows stay in the skill's own steps. Keep a need coarse. Each id is
defined once in `config/org_needs.json`, with a `basis` (`measured` or `derived`) and never a build flag;
the generator writes its queries to the skill's `references/org-needs.md`. Read
`front-matter.md` before adding or editing one: when to write `"none"`, the format.

### Instruction body

Near the top, in this order where practical: `# <Skill Name> — <Short Purpose>`; an intro (what it is for,
who can consume it); **Quick Rules** (5-8 numbered); **DO NOT**; **Entry Conditions**, with adjacent cases for
another skill or `AGENTS.md`; the main workflow; **Examples**; **Validation Checks**. Use imperative
wording, and prefer concise tables and short examples over long narrative.

### Validation Checks and the org read-back

List **offline checks** (no org needed) first. **Org read-backs** prove that a write landed (`AGENTS.md`
→ **Writes to an Org**). A skill that guides any write named there sets
`writes_org: "true"` and puts them under `### Org read-back`; any other skill has neither. Each states:

1. **The query**: a runnable `sf data query`, Tooling API or `GET` call, or a CCI task that only
   reads, with the fields that matter.
2. **What to wait for**: the asynchronous work the write starts and how to tell it has finished, or
   "none" when the write is synchronous.
3. **The comparison**: which stored values must equal what.

Where that is field values on records found by equality filters, known before the write, give the bullet
an expected-state check with `scripts/verify_org_state.py`. The write's own success response is never the
read-back. Where no query can read the value back, say so and tell the agent to label the result
"unverified: human must read back". Read `org-read-back.md` before
writing one: the script's command and limits, a worked example, the generator's checks.

### Source tags and open items

Tag a claim about product behavior with its source, adding a parameter where it helps. The
common tags are `[Help: <article>]`, `[Dev guide: <page>]`, `[Repo: <path>]`,
`[Measured: <date>, <release>, <org shape>]`, `[Platform behaviour, traced]` and `[inferred]`;
other source names follow the same pattern.
A tag names the kind of evidence, never an internal source: this repository is mirrored publicly,
so no tag, claim or note may cite a core path, class, method or line, a branch, a ticket or work
item id, a chat or an internal tool by name. `[Platform behaviour, traced]` stays bare; describe an
internal gate by its effect. Run `check_mirror_safety.py` with the maintainer's private denylist before each push.
When a claim is not settled, add `[Open: <the check that would settle it>]`; if a live check ran, first
state what it showed with a `[Measured: …]` tag.

## Progressive Disclosure: When to Split Sub-Files

Split when the skill is hard to scan, its body is over 18,000 characters
(`scripts/ai/check_skill_size.py`; the gate only prints a notice), only some tasks need the
content, it is reference-heavy or changes on a different cadence, or a Cursor rule or another skill needs
to point at that topic. `structure.md` has every reason and rule.

1. Place it in `references/` (directly when possible); a worked example goes in `examples/`, a template or
   data file in `assets/`, a script in `scripts/` (first read `structure.md` → The script contract).
   Only `SKILL.md`, an optional `README.md` and `tests/` may sit beside them.
2. Link it from the parent `SKILL.md` with a clear "read this when..." condition, and describe it in
   its sub-file list, the only registry. Write the filename as a code span or a Markdown link. Then run
   `generate_skill_manifest.py`.
3. Mark a generated sub-file as generated, with its refresh command. Start any sub-file of more than 500
   lines with a `## Contents` list.
4. After you shorten or split a skill, run
   `python scripts/ai/check_skill_coverage.py --base origin/main --verbose <skill>`. Restore a lost name
   or route, or be able to say why it went, and read the text list: only it shows a changed number or a
   reversed rule.

## Registration Checklist

Read `registration.md` when you add or retire a skill, add a sub-file or a script folder, edit an
index file or a manifest entry, or change the required skill structure. Always:

- Symlink the whole skill directory, relatively, never a copy; when retiring one, remove both links.
- Never hand-edit router rows, the `AGENTS.md` list or the manifest's `related_skills`. Give a new *directory* of
  helper scripts one **Script Reference** row in `skills/README.md`.
- Do not describe a skill's needs anywhere else in prose, a declared org need included; point at the Needs line
  and `setup-tiers`. Keep every file a reader needs in order to plan inside the skill's folder.

## Sub-files

- [`front-matter.md`](references/front-matter.md): read before editing any front matter or org need.
- [`org-read-back.md`](references/org-read-back.md): read before writing Validation Checks or a read-back.
- [`registration.md`](references/registration.md): read when registering anything; has the symlink commands.
- [`structure.md`](references/structure.md): read when writing, laying out or splitting a skill, adding a script, or tagging a claim.
- [`cursor-rules-and-consumption.md`](references/cursor-rules-and-consumption.md): read when adding a Cursor rule that
  injects a skill by file pattern, testing that a non-Cursor tool consumes a skill, or
  checking that a skill still works from a zip, installer or plugin install.

## Examples

### Example 1 — Add a new top-level skill

User request: "Create a skill for authoring pricing waterfall examples."

Do:

1. Create `skills/pricing-waterfall-authoring/SKILL.md`.
2. Include Quick Rules, DO NOT, Entry Conditions, Examples, and Validation
   Checks.
3. Add `metadata` front matter: `area`, `title`, `router`, `min_door`, `full_doors`
   (see [Index metadata](#index-metadata)).
4. Run `python scripts/ai/generate_skill_manifest.py`. It adds the manifest entry
   and the skill's rows in the `AGENTS.md` index and the router.
5. Run validation checks and commit all touched files together.

### Example 2 — Add a focused sub-file

User request: "Add more detailed Robot shadow DOM patterns."

Do:

1. Add or update `skills/robot-testing/references/setup-ui-shadow-dom.md`.
2. Link it from `skills/robot-testing/SKILL.md` with a read condition,
   and describe it in that skill's own sub-file list. Nothing goes in `AGENTS.md`.
3. Do not create a separate top-level skill unless the workflow needs separate
   routing.

### Example 3 — Add a Cursor rule

User request: "Agents keep forgetting to validate skill indexes after editing
skills."

Do:

1. Add or update a `.cursor/rules/*.mdc` rule for `skills/**/*.md`.
2. Name this skill in it and quote the lines they forget.
3. Update the File-Specific Rules table in `skills/README.md` — its sole
   owner. `AGENTS.md` must not regrow a copy.
4. Verify non-Cursor agents can get the same instructions from this skill.

## Validation Checks

For skill-authoring changes, run the applicable checks:

```bash
python scripts/ai/skill_manifest.py --check   # paths resolve; the skill list matches generate_skill_manifest.py
python scripts/ai/skill_manifest.py --list-skills foundations
python scripts/ai/check_skill_staleness.py
python scripts/ai/check_rule_quotes.py       # what Cursor rules quote still stands
python scripts/ai/check_skill_packaging.py   # plugin manifests, skills.sh.json, no symlinks in a skill
```

Also review:

- `check_skill_staleness.py` findings: repoint stale `docs/salesforce/<N>/` links, re-verify or
  mark older pins `not re-verified`, fix Help ids; `<!-- staleness: allow -->` (one line) only
  for a deliberate older-release citation.
- `git diff --stat` for unintended generated or runtime files.
- A skill whose guidance writes to an org sets `writes_org: "true"`, and its
  `### Org read-back` gives the query, what to wait for and the comparison.
- A skill that declares `org_needs`: each need passes both rules in [Org needs](#org-needs),
  or is a license or feature one query shows, and each of its queries was run on an org,
  or its need's basis is `derived` and its row says so.
- `AGENTS.md` (its Skill Index list is generated): `wc -c AGENTS.md`
  against the 25,000-byte repository ceiling; check a fresh client session for
  truncation after changing root instructions.
- `skills/README.md` Script Reference and File-Specific Rules tables (the Skill Router is generated).
- The parent `SKILL.md`'s own sub-file list, for any sub-file you added.
- `.github/copilot-instructions.md` quick-start and entry-point guidance.
