# Change-surface map: skills, new scripts and setup pages

Part of the `doc-consistency` skill ([`SKILL.md`](../SKILL.md)). Read this when you changed how a skill is laid out, described,
packaged or installed, added a script, or changed how someone gets set up. The rest of the map is in `SKILL.md` → **Change-Surface Map**.

| What changed | Docs to verify or update |
| ------------ | ------------------------ |
| New `skills/` file | Its place: `references/`, `examples/`, `assets/` or `scripts/` in the skill folder, never beside `SKILL.md` (`check_skill_packaging.py`); parent `SKILL.md` sub-file list (the only registry); for a new *top-level* skill, its `metadata` frontmatter, then `python scripts/ai/generate_skill_manifest.py` (writes the manifest and both skill indexes) |
| A skill's `min_door`, `full_doors` or `mcp_measured` | Run `generate_skill_manifest.py` (Needs line, router *Needs* column, manifest); then any guide that names that skill's setup, which should point at the Needs line and not restate it |
| A skill's `org_needs`, `config/org_needs.json`, or a class, flow, permission set, object, field, data row or scratch feature that file names | Run `generate_skill_manifest.py` (the skill's `references/org-needs.md`, the **Org needs** line under its Needs line, and the manifest). It refuses a need whose `from` folder no longer holds the file, so a moved or renamed component means editing the registry; rules in `skill-authoring/SKILL.md` → **Org needs** |
| `.claude-plugin/`, `.codex-plugin/` or `skills.sh.json` | `check_skill_packaging.py`; `docs/guides/agent-skill-discovery.md` (routes and the verified table); the *Outside a clone* line in the client notes under `.agents/adapters/` that have one |
| `scripts/ai/build_skills_zip.py` or `.github/workflows/skills-zip.yml` | `docs/guides/agent-skill-discovery.md` (what the zip carries, where a release is found); `scripts/ai/README.md`; `README.md` *Install the skills* |
| `scripts/ai/check_mirror_safety.py` or what it refuses | `skill-authoring/SKILL.md` (evidence tags), `CONTRIBUTING.md` check list, `scripts/ai/README.md` |
| How to get the skills, which setups exist, connecting an org, or installing the build toolchain | One canonical page each: `docs/guides/agent-skill-discovery.md`; `setup-tiers/SKILL.md`; `docs/guides/org-operations.md` (the `setup` skill holds the same sign-in and the plugin and installer commands for an agent to run, and links to the clone command: change them together); `docs/guides/local-installation.md` (with `dev-environment-setup.md`). Every other doc gives a short pointer and a link, and does not restate the steps; `README.md`, `docs/index.md` and `docs/guides/workshop/README.md` are the ones that drift |
| **New** `scripts/<dir>/` with a `README.md` | A `skills/README.md` **Script Reference** row naming its owning skill, or an entry with its reason in `SCRIPT_REFERENCE_EXEMPT` (`scripts/ai/analyze_agent_tooling.py`). `analyze_agent_tooling.py check` fails on a missing row |
| **New** `scripts/*.py` (top level) | `docs/references/repository-layout.md` — top-level utilities are easy to add and never document |
| **New** `scripts/apex/*.apex` | `troubleshooting/SKILL.md` (if it diagnoses a failure) and `.cursor/rules/apex-scripts.mdc` (if it establishes a pattern) |
