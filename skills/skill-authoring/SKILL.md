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
**Needs:** To read and plan: the `sf` CLI or Python, and the repository files a step names (plugin or clone). To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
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
   when every agent must see the rule before selecting a skill, or when adding a
   skill/sub-file to the repository-wide index.
3. **Every top-level skill needs** Quick Rules and Validation Checks. A skill that
   guides writes to an org also sets `writes_org: "true"` in its metadata and gives
   an `### Org read-back` under Validation Checks (see
   [Validation Checks and the org read-back](#validation-checks-and-the-org-read-back)).
   New skills also need DO NOT, Entry Conditions and Examples; existing skills
   gain any they lack incrementally.
4. **Use progressive disclosure** — split sub-files when a skill is approaching
   context bloat, has variant-specific detail, or contains references that only
   some tasks need.
5. **Register new skills everywhere agents discover them** — update
   `skills/README.md` and `AGENTS.md`, and run
   `python scripts/ai/generate_skill_manifest.py` for `.claude/skill-manifest.yml`;
   add matching directory links in `.agents/skills/` and `.claude/skills/`;
   update `.github/copilot-instructions.md` only when Copilot's entry-point
   guidance changes.
6. **Add Cursor rules only for file-pattern reminders** — rules are for
   automatic injection on predictable globs; keep the canonical detailed
   workflow in the skill.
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
- **DO NOT** make a Cursor rule the only source of guidance. Cursor rules are
  supplemental; non-Cursor agents must be able to read equivalent instructions
  from `AGENTS.md` or a skill.
- **DO NOT** edit `CLAUDE.md`; it is an entry-point pointer/symlink to
  `AGENTS.md` in this repository pattern.
- **DO NOT** register PMOS-facing skills in `.claude/skill-manifest.yml` without
  a clear `purpose`, valid `path`, and explicit `consumed_by_pmos` value.
- **DO NOT** write a procedure around hardcoded instance names — a specific model,
  product, org, expression set or dataset. Teach the mechanism and how to **discover** the
  instances; use real names only as clearly-labelled examples. See below.

---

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

## Entry Conditions

Read this skill before making skill-lifecycle changes, including:

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Create a new `skills/<name>/SKILL.md` | Yes | Give it `metadata` front matter, then run `python scripts/ai/generate_skill_manifest.py`, which writes the manifest entry and both skill indexes. |
| Add a sub-file under an existing skill | Yes | Link it from the parent `SKILL.md`, which is the only place sub-files are registered. Do **not** add it to `AGENTS.md`. |
| Add or change `.cursor/rules/*.mdc` | Yes | Confirm the rule mirrors a skill or repository-wide source. |
| Add one universal safety guard | Usually no | Put universal rules directly in `AGENTS.md`; update a skill only if the detailed workflow changes. |
| Add examples/checklists for one task area | Yes | Prefer skill content over `AGENTS.md` detail. |
| Change cross-repo skill discoverability | Yes | Update `.claude/skill-manifest.yml` and test the resolver. |

---

## New Skill vs. `AGENTS.md`

### Create a new skill when guidance is specialized

Create a new skill when at least two of these are true:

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
- Skill router entries for new top-level skills.
- Skill sub-file discovery rows for broadly useful sub-files.
- File-specific rule inventory updates.
- Entry-point changes that affect all tools.

### Update an existing skill instead of creating a new one when it fits

Update an existing skill when the new guidance is an extension of an existing
workflow and does not require independent routing. If the new content is large
or optional, add a linked sub-file rather than a new top-level skill.

---

## Required Sections for Skills

### Discovery metadata

Every top-level `SKILL.md` must start with YAML frontmatter containing `name`
and `description`, following the [Agent Skills specification](https://agentskills.io/specification):

```yaml
---
name: skill-name
description: >-
  Describe the capability and when an agent should select this skill.
---
```

- **`name`**: match the parent directory exactly; use 1–64 lowercase letters,
  digits, or hyphens, with no leading, trailing, or consecutive hyphens.
- **`description`**: a non-empty string of at most 1,024 characters. Describe
  both the capability and concrete task triggers. Distinguish adjacent skills
  where their scopes overlap; keep detailed procedures in the body.
  **Put what sets the skill apart in the first 90 characters**, in the words a user
  would use: a client with many skills installed may cut the rest, "Use when" included.
  Don't spend them on "Revenue Cloud" or a list of verbs. Keep the other trigger words
  after them: where the full text is shown, dropping them sends requests to the wrong skill.
  Apply this when you write or edit a description; older ones need no sweep.
- The stdlib-only repository gate accepts plain or quoted single-line strings
  and folded/literal blocks (`>`, `>-`, `|`, `|-`, with `+` also accepted).
  Use JSON-compatible double quotes or YAML single quotes; use a block for
  multiline text; folded blocks use one uniformly indented paragraph, and literal
  blocks support paragraph breaks. Required discovery fields must be unique top-level keys.
  Other YAML types, aliases and complex scalar syntax are outside this portable
  subset. This is a repository authoring constraint, not the full YAML specification.
- Preserve existing skill names and directories when adding metadata. Put
  frontmatter on the entry point; reference sub-files do not need it.
- Frontmatter enables metadata-based discovery in compatible tools. It does
  not replace the indexes and manifest below or configure native discovery
  paths for every agent.

### Index metadata

The `AGENTS.md` Skill Index and the router in `skills/README.md` are
generated from a `metadata` map in each top-level `SKILL.md`'s frontmatter, after
`name` and `description`:

```yaml
metadata:
  area: transactions
  title: "Quote Negotiation Rounds"
  router: "Model **negotiation or bid rounds** as quote versions: ..."
  min_door: "knowledge"
  full_doors: "workstation"
  index_note: "Python tasks: `cci-orchestration/references/custom-task-authoring.md`"
  version: "1.0.0"
  writes_org: "true"
  org_needs: "usage-tools,qb-catalog"
```

- **`area`**: the router section: `knowledge`, `configuration`, `transactions`,
  `builds`, `enablement`, `maintenance` or `integrations`.
- **`title`**: the skill's display name in the router.
- **`router`**: the "I need to..." cell; markdown allowed. Name a sub-file as a
  code span, not a link.
- **`min_door`**: what a person needs to read the skill and plan from it, one of the
  four doors: `knowledge` (these skill files), `mcp` (a Salesforce MCP Server
  connector on a prepared org), `workstation` (the `sf` CLI or Python, and the
  repository files a step names (plugin or clone)) or `build` (a full clone with the
  build toolchain (the `toolchain` skill)).
- **`full_doors`**: the doors the skill works fully in, comma-separated with no
  spaces and on one line (`"workstation,mcp"`). `build` implies `workstation`,
  so never list both; nothing implies `mcp`. `min_door` may not rank above every
  entry (`knowledge` < `mcp` = `workstation` < `build`), and unless it is `knowledge`
  it must be a door the list opens (`build` opens `workstation`; `mcp` and
  `workstation` are separate routes, so `min_door: workstation` with
  `full_doors: "mcp"` is refused). `knowledge` stands alone:
  never list it with another door. The router's *Needs* column shows
  `min_door → full_doors`, or the one door when they are equal. The Needs line joins
  several full doors with " or " in the order `full_doors` lists them, so list them in
  the order to read them.
- **Choosing doors**: `python scripts/ai/propose_skill_doors.py` prints a first-pass
  `full_doors` for every skill from the commands it names; read the skill and correct
  it. `full_doors` is `build` when any step needs `cci`, the build harness or another
  build-only tool with no stated alternative; `workstation` when every such step has a
  stated non-`cci` alternative, or the skill needs only `sf`, Python or repository
  files; `knowledge` when it needs none of them. A step that tells the reader to follow
  a `build` skill (such as `doc-consistency`) or to run `scripts/ai/pr_gate.py` is itself
  a build step: label it `build` unless the step names an alternative. A "see also"
  pointer that is not a step does not count. `min_door` is what a person needs to
  read the skill and plan from it: usually `knowledge`, raised to `workstation` when the
  skill is a procedure over a script toolkit or a private repository and has nothing to
  plan without them, and to `build` when it is about running builds. Add `mcp` only with
  a dated measurement (`mcp_measured`). Labels never overstate.
- **`mcp_measured`**: `"YYYY-MM-DD"`, required when `full_doors` lists `mcp`: the
  date of the live check that showed the skill works through the MCP Server.
  Omit it otherwise: the generator refuses it on a skill with no `mcp` door. It copies
  the date into the skill's manifest entry.
- **`index_note`** (optional): a parenthetical after the skill's name in the
  `AGENTS.md` list.
- **`version`**: `"MAJOR.MINOR.PATCH"`, required when the skill's manifest entry
  has a non-empty `consumed_by_pmos`. The generator copies it into the manifest
  entry. Bump MINOR when the guidance changes in substance, MAJOR when you remove
  or rename something a consumer may rely on, PATCH for fixes. The bump is your
  call; no check enforces it.
- **`writes_org`** (optional): `"true"` when the skill guides writes to an org; it
  then needs an `### Org read-back` under Validation Checks (see
  [Validation Checks and the org read-back](#validation-checks-and-the-org-read-back)).
  Omit it for a skill that only reads, plans or edits local files; there is no
  `"false"`. The generator checks it (see the section linked above) but does not copy
  it into the indexes or the manifest.
- **`org_needs`** (optional): what an org must already hold before the skill's commands and
  scripts run: need ids from `config/org_needs.json`, comma-separated with no spaces, or
  `"none"`, which stands alone. See [Org needs](#org-needs).
- Quote `title`, `router`, `min_door`, `full_doors`, `mcp_measured`, `index_note`,
  `version`, `writes_org` and `org_needs` with double quotes, each on one line, escaping only `"` and `\` (as `\"` and `\\`); `area` may
  be plain.

The generator also keeps a **Needs** line in each `SKILL.md`, between
`<!-- BEGIN GENERATED: needs -->` and `<!-- END GENERATED: needs -->` on the lines
after the first `# ` heading. It inserts the region when absent and rewrites it
from `min_door` and `full_doors`; never edit between the markers. A skill with no
`# ` heading, or with only one marker, is refused. `version`, `min_door`, `full_doors`, and
`mcp_measured` and `org_needs` (when set) are also copied into the skill's manifest entry.

`python scripts/ai/generate_skill_manifest.py` rewrites both indexes, the
per-skill Needs lines and org needs blocks, and the manifest; `--check`, and `skill_manifest.py --check`
in the PR gate, fail when any of them is stale. The router sorts by `title`, the `AGENTS.md` list by id.

### Org needs

Doors say what the workstation must have; `org_needs` says what the org must already hold.
Something is a need when both are true:

1. A command or script of the skill reads or calls it. A prose example is not a need.
2. No step of the skill creates it on the org the skill is used against. A step that runs only
   inside a full build, or only when a build flag is on, does not count as creating it.

A platform license or feature the skill is about is a need when one query can show it. Applied
state (an overlay applied, a job patched, a procedure active) and a setting no query shows stay
in the skill's own steps. Keep a need coarse: about one per part of a build that skills lean on,
with one to three things to look for. It is a spot check that the part is there, not a list of
its contents. `"none"` says you read the skill for this and found nothing; no key says nobody
has looked. Skills gain the key area by area.

| Skill | `org_needs` | Why |
|---|---|---|
| `txn-data-harness` | `"qb-catalog,usage-tools"` | Its scenario files name sample products, and its rating stage calls an Apex class from an optional bundle, which starts a flow. The active tax treatment is not a need: its Active status is applied state, and the harness looks for it at the start and stops with instructions when there is none |
| `promotions` | `"promotions-license"` | A license one query shows; its runbook checks the same license before the flow. The rule library is not a need: the skill's own on-demand flow creates it (rule 2) |
| `document-generation` | `"docgen-bundle"` | Its read-back queries one permission set, which stands in for the optional bundle; the bundle's templates are not listed one by one. It is for template and data mapper work on an org already built: the flow that deploys the bundle is what provides it |

Each id is defined once in `config/org_needs.json`, and only while a skill names it:

- `title` (what the block calls it), `source` (where it comes from, in words), `basis`
  (`measured` or `derived`) and, when measured, `measured`: the date, release and org shape.
- `look_for`: one or more of `apex_class`, `flow` (met when active), `permission_set`,
  `object`, `license`, `field` (`Object.Field`) and `record`
  (`{"sobject": "Product2", "where": {"StockKeepingUnit": "QB-DB"}}`: text fields only, met
  by one row or more).
- Each `look_for` item says where it comes from: `from`, a folder of this repository, which the
  generator checks for the matching file (for a record, a row of `<sobject>.csv`);
  `scratch_feature`, which it checks against the org definitions under `orgs/`; or neither, for
  a platform thing no file here provides, and then `basis` must be `measured`.
- Never a build flag. Which flags deploy a folder is in `cumulusci.yml`, and a hand-kept copy
  of that goes stale.

The generator writes a block right after the Needs region, between
`<!-- BEGIN GENERATED: org needs -->` and `<!-- END GENERATED: org needs -->`; never edit
between the markers, and a skill with only one of them is refused. It holds each need's
queries, what they return when the need is met, where the need comes from, and what an agent
does when one is not met: report it and let the person choose. The block stands without the registry, so it still works in a skills-only install. A
skill with `"none"` or no key has no block. A met need shows the thing exists, not that the
skill will work. Each of the seven query forms was run as an admin user [Measured: 2026-12-23,
264, Enterprise scratch org], and the row of a need whose basis is `derived` says its own
queries were not. [Open: run a block's queries as a user without admin permissions, on an org
this repository did not build, and on a build without the optional bundles]

### Native discovery links

Keep skill content under `skills/<name>/`. For each top-level skill,
track a relative directory symlink in both `.agents/skills/` and
`.claude/skills/`, targeting `../../skills/<name>`. Link the whole
directory so supporting files remain available; do not copy skill bodies.
When adding or retiring a skill, update both link sets in the same change.

For a new skill, run from the repository root, replacing `skill-name`:

```sh
ln -s ../../skills/skill-name .agents/skills/skill-name
ln -s ../../skills/skill-name .claude/skills/skill-name
```

Verify both paths resolve after a fresh Git checkout and are tracked as
symlinks (mode `120000` in `git ls-files -s`). Check the client's native
listing for missing or duplicate entries, then invoke one representative
skill. Record the tested client/version and any unavailable clients rather
than claiming universal support. See
[the discovery guide](../../docs/guides/agent-skill-discovery.md) for
client verification and the catalog fallback.

### Instruction body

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
   - `### Org read-back` when the skill guides writes to an org (below).

Use imperative wording. Prefer concise tables and short examples over long
narrative. Keep detailed reference material in linked sub-files.

### Validation Checks and the org read-back

Validation Checks hold two kinds of check, and a reader must be able to tell them apart:

- **Offline checks** need no org: unit tests, validators, generators in `--check` mode,
  `git diff` review. List them first.
- **Org read-backs** prove that a write landed. `AGENTS.md` → **Writes to an Org** makes
  one mandatory after every write. A skill that guides writes (DML, `sf data`, deploys,
  SFDMU loads, Connect API calls, anonymous Apex, CCI tasks or flows that do any of
  these) sets `writes_org: "true"` in its metadata and puts them under
  `### Org read-back`.

Each org read-back states three things:

1. **The query**: a runnable `sf data query`, Tooling API or `GET` call, or a CCI task that
   only reads, with the fields that matter.
2. **What to wait for**: the asynchronous work the write starts (a flow, a queued job, a
   decision table refresh, a context persist, an activation) and how to tell it has
   finished. Write "none" when the write is synchronous.
3. **The comparison**: which stored values must equal what, so a mismatch is visible.

Where the comparison is field values on records found by equality filters, and the values
are known before the write, give the bullet an expected-state check: the agent writes the
values into a JSON file before the write, and after the wait runs
`python scripts/verify_org_state.py --target-org <sf_alias_or_username> --expect <file>`
(from a plugin install, the script's full path, run from your own folder).
The script makes the comparison, not the agent: exit 0 is verified, 1 a mismatch, 2
unverified, and each run leaves a receipt under `.readback/` of the output folder (the repository root when run
from inside a clone); the script prints the receipt's path. The file format and the limits
are in the script's docstring: the expected values are still the writer's intent, and a value
equal to the one before the write passes even if the write did nothing. Comparisons it cannot express (counts across related records, values
computed from a CSV, Tooling API or `GET` reads) stay as a query and a written comparison.

The write's own success response is never the read-back. Where no query can read the
value back, say so in the skill and tell the agent to label the result "unverified:
human must read back", as `AGENTS.md` requires. For example:

```markdown
### Org read-back

- After `insert_quantumbit_pricing_data` (wait for: none; the load is synchronous), run
  `sf data query -q "SELECT CurrencyIsoCode, ProductSellingModel.Name, UnitPrice FROM PricebookEntry WHERE Product2.StockKeepingUnit = 'QB-API' AND Pricebook2.IsStandard = true" --target-org <sf_alias_or_username>`
  and compare with `datasets/sfdmu/qb/en-US/qb-pricing/PricebookEntry.csv`: its first
  column is the key `<SKU>;<ProductSellingModel.Name>;<CurrencyIsoCode>`. Expect exactly
  one org row for each CSV row whose key starts with `QB-API;`, none extra, and each
  `UnitPrice` equal to its CSV row's.
```

This load does not refresh the decision tables that read these prices. That refresh is
a separate write with its own read-back (see `decision-tables`); a skill that guides
both gives one bullet for each.

A skill that only reads, plans or edits local files omits `writes_org` and has no
`### Org read-back`.

`python scripts/ai/generate_skill_manifest.py` (and `skill_manifest.py --check` in the PR
gate) enforces the structure, not the content: it fails a top-level skill with no
`## Validation Checks`, a `writes_org: "true"` skill with no `### Org read-back` under it,
and an `### Org read-back` without `writes_org`. Headings inside code fences or HTML
comments do not count. Whether the query, wait and comparison are right is the reviewer's check.

### Source tags and open items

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

## Progressive Disclosure: When to Split Sub-Files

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

---

## Registration Checklist

### `skills/README.md`

The Skill Router is generated: for a new top-level skill, give it `metadata`
(see [Index metadata](#index-metadata)) and run
`python scripts/ai/generate_skill_manifest.py`; never add a row by hand.

Also update the "How Skills Are Structured" section if the required skill
structure changes, and update the Cursor rules table when adding or removing a
rule.

### What the skill needs, and where it installs

- Set `min_door` and `full_doors` from what the skill's steps run (see
  [Index metadata](#index-metadata)), then regenerate: the **Needs** line under the
  title and the router's *Needs* column come from them. Do not describe a skill's
  needs anywhere else in prose; guides point at the Needs line and at
  [`setup-tiers`](../setup-tiers/SKILL.md). The same holds for an org need once the skill
  declares it (see [Org needs](#org-needs)): do not restate it in prose as a flag name.
- List `mcp` only with a dated `mcp_measured`: the live check that showed the skill works
  through a Salesforce MCP Server connector. What has been measured is in
  [`mcp-door.md`](../mcp-integration/references/mcp-door.md).
- A skill is also installed without the repository (zip, installer) and inside a plugin.
  Keep every file a reader needs in order to plan inside the skill's folder, and run `python scripts/ai/check_skill_packaging.py`.
  [Testing a no-clone install](references/cursor-rules-and-consumption.md#testing-a-no-clone-install)
  has the check.

### `AGENTS.md`

Update `AGENTS.md` for:

- Nothing for a new top-level skill: the **AI Agent Skill Index** list and the
  router in `skills/README.md` are generated from each skill's `metadata`
  front matter (see [Index metadata](#index-metadata)). Do not edit between their
  `BEGIN GENERATED`/`END GENERATED` markers.
- A new *directory* of helper scripts, as one row in **Script Reference** naming
  the owning skill — never the individual commands.
- New universal safety guards or project-wide conventions.

Do **not** update `AGENTS.md` for a new sub-file (the parent `SKILL.md` owns
that) or a new Cursor rule (`skills/README.md` owns that).

Keep `AGENTS.md` concise. It routes agents and defines global rules; detailed
procedures belong in owning skills. This repository's working ceiling is
**25,000 bytes**, measured with `wc -c AGENTS.md`. This is a repository target,
not a universal model context limit. Codex's default `project_doc_max_bytes`
is **32 KiB (32,768 bytes)** for the combined project instruction chain;
nested instruction files also consume that budget. Other clients have their
own loading behavior. Preserve headroom and universal safety rules; move
history and detailed procedures to linked guides before growing the root file.
See the [Codex instruction-loading reference](https://learn.chatgpt.com/docs/agent-configuration/agents-md).

### `.claude/skill-manifest.yml`

Every skill folder has a `foundations.skills` entry, and part of it is generated.
After adding a skill or a sub-file, run `python scripts/ai/generate_skill_manifest.py`:
it adds the entry, sets `path`, lists the folder's other `.md` files as
`sub_skills`, and lists as `related_skills` the other skills those files link to
(Markdown links outside code and comments, read as the link check reads them; never
edit the list by hand). `skill_manifest.py --check` fails until you do. A new entry looks like:

```yaml
- id: skill-authoring
  path: skills/skill-authoring/SKILL.md
  purpose: "Skill lifecycle, registration, Cursor rule, and non-Cursor consumption guidance"
  consumed_by_pmos: []
```

The generated `purpose` is the SKILL.md `description`; rewrite it as a shorter
purpose if you like, since the generator keeps a purpose once it exists. Add
`consumed_by_pmos` targets and other fields by hand only when they add real
resolver value, such as `tooling`, `grounding_inputs`, or `governs`. A `sub_skills`
item outside the skill folder is kept; one inside it is maintained for you.

### `.github/copilot-instructions.md`

This file should remain a concise pointer to `AGENTS.md` and the skill system.
Update it only when:

- The canonical entry points change.
- Copilot needs a new quick-start step to discover or consume skills.
- The rule/skill layout changes in a way that affects Copilot users.

Do not mirror every skill row here; Copilot should read `AGENTS.md` for the
canonical index.

---

## Cursor Rules for File-Pattern Injection

<a name="cursor-rules-for-file-pattern-injection"></a>

Moved to [`cursor-rules-and-consumption.md`](references/cursor-rules-and-consumption.md#cursor-rules-for-file-pattern-injection): authoring a Cursor rule that injects a skill by file pattern.

---

## Testing Non-Cursor Consumption

<a name="testing-non-cursor-consumption"></a>

Moved to [`cursor-rules-and-consumption.md`](references/cursor-rules-and-consumption.md#testing-non-cursor-consumption): testing that a non-Cursor tool consumes the skill.

---

## Sub-files

- [`cursor-rules-and-consumption.md`](references/cursor-rules-and-consumption.md): read when adding a Cursor rule that
  injects a skill by file pattern, when testing that a non-Cursor tool consumes a skill, or
  when checking that a skill still works from a zip, installer or plugin install.

## Examples

### Example 1 — Add a new top-level skill

User request: "Create a skill for authoring pricing waterfall examples."

Do:

1. Create `skills/pricing-waterfall-authoring/SKILL.md`.
2. Include Quick Rules, DO NOT, Entry Conditions, Examples, and Validation
   Checks.
3. Add `metadata` front matter: `area`, `title`, `router` (see
   [Index metadata](#index-metadata)).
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
2. Keep the rule short and point to this skill plus doc-consistency.
3. Update the File-Specific Rules table in `skills/README.md` — its sole
   owner. `AGENTS.md` only points at it and must not regrow a copy.
4. Verify non-Cursor agents can get the same instructions from this skill.

## Validation Checks

For skill-authoring changes, run the applicable checks:

```bash
python scripts/ai/skill_manifest.py --check
python scripts/ai/skill_manifest.py --list-skills foundations
python scripts/ai/check_skill_staleness.py
python scripts/ai/check_skill_packaging.py   # plugin manifests, skills.sh.json, no symlinks in a skill
python scripts/validate_sfdmu_v5_datasets.py
```

`scripts/ai/build_skills_zip.py --out <dir> --version <v>` builds the skills-only zip from
git-tracked files; how a release is cut is in `scripts/ai/README.md`.

Also review:

- `check_skill_staleness.py` findings: repoint stale `docs/salesforce/<N>/` links, re-verify or
  mark older pins `not re-verified`, fix Help ids; `<!-- staleness: allow -->` (one line) only
  for a deliberate older-release citation.
- `git diff --stat` for unintended generated or runtime files.
- A skill whose guidance writes to an org sets `writes_org: "true"`, and its
  `### Org read-back` gives the query, what to wait for and the comparison.
- A skill that declares `org_needs`: each need passes both rules in [Org needs](#org-needs),
  or is a license or feature one query shows, and each query in its block was run on an org,
  or its need's basis is `derived` and its row says so.
- `AGENTS.md` Script Reference table (the Skill Index list is generated), plus `wc -c AGENTS.md`
  against the 25,000-byte repository ceiling; check a fresh client session for
  truncation after changing root instructions.
- `skills/README.md` File-Specific Rules table (the Skill Router is generated).
- The parent `SKILL.md`'s own sub-file list, for any sub-file you added.
- `.github/copilot-instructions.md` quick-start and entry-point guidance.
- `python scripts/ai/skill_manifest.py --check`: paths resolve and the skill list matches `generate_skill_manifest.py`.
