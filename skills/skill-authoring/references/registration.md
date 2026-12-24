# Registering a Skill

Read this when you add, rename or retire a top-level skill, add a sub-file or a script folder, change
`AGENTS.md`, or edit a manifest entry. It has the symlink commands and what to update in each index
file. The short form is in [`SKILL.md`](../SKILL.md#registration-checklist); this text moved from there.

## Native discovery links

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
[the discovery guide](../../../docs/guides/agent-skill-discovery.md) for
client verification and the catalog fallback.

---

## Registration Checklist

### `skills/README.md`

The Skill Router is generated: for a new top-level skill, give it `metadata`
(see [Index metadata](front-matter.md#index-metadata)) and run
`python scripts/ai/generate_skill_manifest.py`; never add a row by hand.

Also update the "How Skills Are Structured" section if the required skill
structure changes, update the Cursor rules table when adding or removing a
rule, and give a new *directory* of helper scripts one row in **Script Reference**
naming the owning skill, never the individual commands.

### What the skill needs, and where it installs

- Set `min_door` and `full_doors` from what the skill's steps run (see
  [Index metadata](front-matter.md#index-metadata)), then regenerate: the **Needs** line under the
  title and the router's *Needs* column come from them. Do not describe a skill's
  needs anywhere else in prose; guides point at the Needs line and at
  [`setup-tiers`](../../setup-tiers/SKILL.md). The same holds for an org need once the skill
  declares it (see [Org needs](front-matter.md#org-needs)): do not restate it in prose as a flag name.
- List `mcp` only with a dated `mcp_measured`: the live check that showed the skill works
  through a Salesforce MCP Server connector. What has been measured is in
  [`mcp-door.md`](../../mcp-integration/references/mcp-door.md).
- A skill is also installed without the repository (zip, installer) and inside a plugin.
  Keep every file a reader needs in order to plan inside the skill's folder, and run `python scripts/ai/check_skill_packaging.py`.
  [Testing a no-clone install](cursor-rules-and-consumption.md#testing-a-no-clone-install)
  has the check.

### `AGENTS.md`

Update `AGENTS.md` for:

- Nothing for a new top-level skill: the **AI Agent Skill Index** list and the
  router in `skills/README.md` are generated from each skill's `metadata`
  front matter (see [Index metadata](front-matter.md#index-metadata)). Do not edit between their
  `BEGIN GENERATED`/`END GENERATED` markers.
- New universal safety guards or project-wide conventions.

Do **not** update `AGENTS.md` for a new sub-file (the parent `SKILL.md` owns
that), a new Cursor rule or a new script directory (`skills/README.md` owns those).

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

### The skills zip

`scripts/ai/build_skills_zip.py --out <dir> --version <v>` builds the skills-only zip from
git-tracked files; how a release is cut is in `scripts/ai/README.md`.
