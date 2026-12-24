# Scope and Structure of a Skill

Read this when you write a new skill, decide between a new skill, an existing one and `AGENTS.md`,
lay out a skill's body, tag a claim, or split a sub-file out. It has the do and don't table for real names, good
skill candidates, what each section holds, the source tags, and every reason and rule for a split.
For these topics [`SKILL.md`](../SKILL.md) states the rules in short; the full text is here.

## Instances vs. mechanism

A skill that hardcodes the instances it happened to be written against becomes a runbook
for one scenario and quietly wrong for every other. It also ages badly: the moment a
vertical is added or a name changes, the skill is misleading rather than merely
incomplete.

**Write procedures against a placeholder, and give the reader a way to fill it in:**

| Do | Don't |
|----|-------|
| `-o version_full_names "<Version>"`, with a query that finds `<Version>` | `-o version_full_names "QuantumBitBundle_V1"` as the instruction |
| "the discriminator is `UsageType = 'Constraint'`" | "the constraint models are X, Y and Z" |
| A **Discovery** section near the top: what the org has, what the repo ships, what the flow uses | An inventory presented as the operative list |

**Real names are still valuable — in three specific places:**

1. **A clearly-labelled examples/worked-example section.** "Worked example — adding
   `QB-CMT-TKN-BND` to `QB-COMPLETE`; substitute your own."
2. **A "what this repo ships today" table**, marked as a snapshot that will age, with the
   discovery command that supersedes it.
3. **Recording a deliberate policy decision** that is genuinely repo-specific — e.g.
   "exactly one model per family may be active; Bundle is the chosen one, Complete and PCM
   are kept inactive for A/B". That is real, durable knowledge and belongs written down.

The distinction is whether the name is the **instruction** (wrong) or the **illustration
or recorded state** (right).

`skills/expression-sets/references/expression-set-types.md` is the model to copy: it grounds its type table
in a live query, then lists instances in a column explicitly headed *"Shipped example(s)
in this repo"*.

**Scope the claim, too.** "Only one X may be active" is a different statement from "only
one X per family may be active"; the second is true here and the first is not. An
over-broad rule reads as authoritative and sends someone deactivating unrelated records.

---

## New Skill vs. `AGENTS.md`

### Create a new skill when guidance is specialized

Create a new skill when it answers a different user question from every existing skill
and at least two of these are true:

- The workflow applies to a specific task family, not every repository action.
- The guidance needs examples, decision tables, validation commands, or
  troubleshooting branches.
- The content would make `AGENTS.md` longer without helping every agent.
- Agents should load it only after recognizing a task type.
- The workflow may grow sub-files, references, scripts, or templates.

Good skill candidates:

- Authoring release enablement exercises.
- Creating SFDMU data plans.
- Validating ERD/schema drift.
- Writing Robot Framework tests.
- Authoring and registering AI-agent skills.

### Update `AGENTS.md` when guidance is universal

Update `AGENTS.md` when the rule must be visible before an agent chooses a
skill, including:

- Safety-critical DO NOT rules.
- Repository-wide conventions.
- Entry-point changes that affect all tools.

### Update an existing skill instead of creating a new one when it fits

Update an existing skill when the new guidance is an extension of an existing
workflow and does not require independent routing. If the new content is large
or optional, add a linked sub-file rather than a new top-level skill.

---

## Instruction body

Every top-level `SKILL.md` should include these sections near the top, in this
order where practical:

1. `# <Skill Name> — <Short Purpose>`
2. Intro paragraph: what the skill is for and who can consume it.
3. `## Quick Rules`
   - 5-8 numbered rules.
   - State the most important decisions and commands.
4. `## DO NOT`
   - Explicit safety constraints.
   - Include destructive actions, generated-output rules, source-of-truth rules,
     and tool-specific traps.
5. `## Entry Conditions`
   - Table or bullets describing when to read the skill.
   - Include adjacent cases that should use another skill or `AGENTS.md`.
6. Main workflow sections.
7. `## Examples`
   - Small, concrete examples that demonstrate routing and expected edits.
8. `## Validation Checks`
   - Commands and review checks agents should run before commit/PR.
   - `### Org read-back` when the skill guides writes to an org (see [`org-read-back.md`](org-read-back.md)).

Use imperative wording. Prefer concise tables and short examples over long
narrative. Keep detailed reference material in linked sub-files.

---

## Source tags

Tag a claim about product behavior with its source, adding a parameter where it helps. The
common tags are `[Help: <article>]`, `[Dev guide: <page>]`, `[Repo: <path>]`,
`[Measured: <date>, <release>, <org shape>]`, `[Platform behaviour, traced]` and `[inferred]`;
other source names follow the same pattern.
A tag names the kind of evidence, never an internal source: this repository is mirrored publicly,
so no tag, claim or note may cite a core path, class, method or line, a branch, a ticket or work
item id, a chat or an internal tool by name. `[Platform behaviour, traced]` stays bare; describe an
internal gate by its effect. Keep the claim and drop the source (`check_mirror_safety.py`, gated
as `mirror_safety`; `mirror-safety: allow` exempts a line). Internal repo and tool names are matched from a private denylist the maintainer holds; without it only structural patterns run, so run it with the denylist before each push (see `scripts/ai/README.md`).
When a claim is not settled, add `[Open: <the check that would settle it>]`. If a live check
ran, first state what it showed with a `[Measured: …]` tag. List every open item with
`rg -n '\[Open:' skills`.

---

## When to split

Split a sub-file when any of these are true:

- The top-level skill is becoming difficult to scan or its `SKILL.md` body is over 18,000
  characters. That is the target, which leaves headroom under the length some clients flag;
  `python scripts/ai/check_skill_size.py` measures it, and the gate only prints a notice.
- Only some tasks need the content, such as one product domain, one framework,
  one release, or one advanced troubleshooting path.
- The content is reference-heavy: generated indexes, object maps, feature
  inventories, examples, or large decision tables.
- The content changes on a different cadence from the parent skill.
- A Cursor rule or another skill needs to point agents directly to that focused
  topic.

Sub-file rules:

1. Place the file in the parent skill's `references/` folder: a worked example in `examples/`, a
   template to copy or a data file in `assets/`, a script in `scripts/`. Only `SKILL.md`, an
   optional `README.md` and these folders (plus `tests/`) may sit at a skill's root;
   `check_skill_packaging.py` fails anything else. A shared docs artifact stays where it is.
2. Link the sub-file from the parent `SKILL.md` with a clear "read this when..."
   condition.
3. Describe it in the parent `SKILL.md`'s own sub-file list. That list is the
   only registry — `AGENTS.md` carries no second-level index, so a sub-file that
   is not described by its parent is effectively undiscoverable. **Write the
   filename as a code span (`` `references/sub-file.md` ``) or a Markdown link** — those are
   the two forms `analyze_agent_tooling.py check` recognizes as registration, so
   a name mentioned only in running prose fails the gate. A path relative to the
   skill directory, to `skills/`, or to the repo root all work, as does a
   glob (`` `references/domains/*.md` ``) for a whole sub-directory.
4. Keep sub-files directly in `references/` when possible; a group folder inside it, such as
   `references/elements/`, is fine. Avoid nested reference chains.
5. If a sub-file is generated, mark it as generated and document the command
   that refreshes it.
6. Start a sub-file of more than 500 lines with a `## Contents` list of its sections.
7. After you shorten or split a skill, run
   `python scripts/ai/check_skill_coverage.py --base origin/main --verbose <skill>`. It lists the names,
   text, files and routes that are gone. Restore a lost name or route, or be able to say why it went, and
   read the text list: a changed number or a reversed rule shows only there. The gate only prints a notice.
