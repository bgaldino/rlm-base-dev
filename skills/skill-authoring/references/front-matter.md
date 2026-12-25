# Front Matter: Discovery, Index and Org Needs Metadata

Read this before writing or changing any front matter key of a `SKILL.md`, choosing a skill's
doors, or adding an org need. It has an example of each block, what every key accepts, and what
the generator refuses. The short form is in [`SKILL.md`](../SKILL.md#discovery-metadata); this
text moved from there.

## Discovery metadata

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
  not replace the indexes and manifest or configure native discovery
  paths for every agent.

## Index metadata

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
  [Validation Checks and the org read-back](org-read-back.md#validation-checks-and-the-org-read-back)).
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
per-skill Needs lines and org needs files, and the manifest; `--check`, and `skill_manifest.py --check`
in the PR gate, fail when any of them is stale. The router sorts by `title`, the `AGENTS.md` list by id.

## Org needs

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
has looked. Skills gain the key area by area. A skill that only reads an org (no `writes_org`)
may declare the key too, by the same two rules. Most such skills run nothing against an org
and need not.

| Skill | `org_needs` | Why |
|---|---|---|
| `txn-data-harness` | `"qb-catalog,usage-tools"` | Its scenario files name sample products, and its rating stage calls an Apex class from an optional bundle, which starts a flow. The active tax treatment is not a need: its Active status is applied state, and the harness looks for it at the start and, when there is none, stops with instructions at the stage that ingests a Posted invoice |
| `promotions` | `"promotions-license"` | A license one query shows; its runbook checks the same license before the flow. The rule library is not a need: the skill's own on-demand flow creates it (rule 2) |
| `document-generation` | `"docgen-bundle"` | Its read-back queries one permission set, which stands in for the optional bundle; the bundle's templates are not listed one by one. It is for template and data mapper work on an org already built: the flow that deploys the bundle is what provides it |
| `schema-validation`, `implementation-planning` | `"none"` | Read-only skills whose scripts read an org and report what it holds. Nothing has to be there first: an object the org lacks, or a section that cannot be read, is a result. Which org a schema baseline should come from (a fresh build) is the skill's own rule, and no query shows it |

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

The generator writes the block to the skill's `references/org-needs.md`, whole, and one
**Org needs** line that points to it, inside the Needs region under the Needs line. That
line registers the file, so do not list it again among the skill's sub-files. The table
does not sit in the body, because it costs 1,000 characters or more and the pointer about 100.
Never edit the file or the line, and never write a `references/org-needs.md` of your own:
the generator refuses one it did not write, one in a skill that declares no need (delete it
when the key goes), and a `SKILL.md` that still holds an org needs marker. The block holds
each need's queries, what they return when the need is met, where the need comes from, and
what an agent does when one is not met: report it and let the person choose. It stands without
the registry, so it still works in a skills-only install. A skill with `"none"` or no key has
no file and no line. A met need shows the thing exists, not that the skill will work. Each of the seven query forms was run as an admin user [Measured: 2026-12-23,
264, Enterprise scratch org], and the row of a need whose basis is `derived` says its own
queries were not. [Open: run a block's queries as a user without admin permissions, on an org
this repository did not build, and on a build without the optional bundles]
