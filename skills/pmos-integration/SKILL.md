---
name: pmos-integration
description: >-
  Optional cross-repo skill manifest pattern for maintainers with PMOS access,
  connecting Foundations (rlm-base-dev) and
  PMOS (pmos-revenue-cloud). Use when a skill needs to read content from the
  other repo (PRDs, demo scripts, capability roadmap, schema, Help articles,
  scenario reference) without forking or duplicating it. Documents the temporal
  split (PMOS = future state, Foundations = current state), the resolver, and
  when each side is canonical.
metadata:
  area: integrations
  title: "PMOS Integration"
  router: "Cross-repo skill manifest (PMOS ↔ Foundations)"
  min_door: "knowledge"
  full_doors: "workstation"
---

# PMOS ↔ Foundations Integration

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

A cross-repo skill manifest that lets agents in either repo discover and consume content from the other read-only. Both repos work standalone today; the manifest upgrades what each can do when the other is present.

## Availability

PMOS is an optional private repository for maintainers with access. Public users
can use Foundations skills and checked-in references without it. Skip cross-repo
lookups when the clone is absent; do not copy private PMOS content into public
contributions. The [skill catalog](../README.md) provides standalone starting points.

## Quick Rules

1. **Temporal split is the framing.** PMOS is canonical for *future state* (PRDs, roadmap, proposed schema changes). Foundations is canonical for *current state* (built schema, deployed flags, real records). Don't put proposed-but-not-built content in Foundations; don't put runtime-verified state in PMOS.
2. **Manifest is read-only on both sides.** Foundations consumes PMOS via local clone path; PMOS does the same in reverse. Each maintainer keeps full control of what they own.
3. **Filesystem-level, not API-level.** No servers, no auth, no CI dependency. The resolver looks for `$FOUNDATIONS_REPO_ROOT` / `$PMOS_REPO_ROOT` env vars or sibling-directory layout (`../pmos-revenue-cloud`, `../rlm-base-dev`). A repo's own section always resolves to the checkout it runs in, ahead of those hints, so a worktree or renamed clone audits itself; the env vars and siblings locate the *other* repo. PMOS is internal, so the public manifest names no URL for it (`repo_url_env: RLM_PMOS_REPO_URL`). Set `RLM_PMOS_REPO_URL` to the PMOS remote URL in your shell profile (not the tracked `.envrc`): `--check` then verifies a found clone by its remote and rejects a stale or foreign one. Unset, a clone at a hint path is accepted as UNVERIFIED and `--check` says which variable to set.
4. **Degrades gracefully.** If a sibling clone isn't present, the consumer skill operates standalone. Nothing breaks; the upgrade just isn't available.
5. **Per-skill opt-in.** Each side decides which of their skills consume from the other. Not all-or-nothing.
6. **PMOS is document-centric — not a code project.** Don't propose Python or build automation in PMOS. PMOS's side of the manifest is purely declarative YAML.

## DO NOT

1. **DO NOT** copy or fork PMOS content into Foundations (or vice versa). The whole point is no duplication — the manifest is the wire.
2. **DO NOT** use git submodules or symlinks for cross-repo grounding. They're operationally fragile across OS layouts and break Claude Code skill discovery.
3. **DO NOT** ship Python/build tooling into PMOS. PMOS is doc-centric; the resolver lives in Foundations and reads PMOS content as static files.
4. **DO NOT** assume PMOS data is current-state truth. Per the temporal split, PMOS may carry proposed/future content that hasn't been built yet. For real-state queries (does this field exist? does this flag deploy?), use Foundations.
5. **DO NOT** assume Foundations covers future-state content. PMOS owns roadmap, PRDs, capability map. Foundations doesn't carry that authoritatively.

## What Each Repo Owns

| Concern | Canonical source | Why |
|---|---|---|
| Object/field schema (what exists today) | **Foundations** (`docs/erds/erd-data.json`) | Verified against live orgs and the platform schema definitions |
| 935 Salesforce Help articles per release | **Foundations** (`docs/salesforce/{release}/help/`) | Mirrored from help.salesforce.com, diffable across releases |
| QB scenario reference (real demo records) | **Foundations** (`docs/enablement/master/qb-scenario-reference.md`) | The records `prepare_rlm_org` actually loads |
| RLM business APIs reference | **Foundations** (`skills/rlm-business-apis/`) | API endpoints + working examples |
| `prepare_rlm_org` flow + 41 feature flags | **Foundations** (`cumulusci.yml`) | The build itself |
| PRDs (proposed features) | **PMOS** (`docs/Releases/{release}/`) | Per-release authoring layer |
| Roadmap / capability map | **PMOS** (`context/CAPABILITIES.md`) | PM-owned status: Beta → GA → deprecated |
| PM authoring skills (prd, demo-script, sales-enablement, release-notes, presentation, documentation, spec, technical-review) | **PMOS** (`.claude/skills/`) | Skill count is measured from the resolved clone: `skill_manifest.py --check` prints "skills on disk: N" |
| Multi-agent review personas (csm, eng-lead, ux-designer, etc.) | **PMOS** (`.claude/agents/`) | Reviewer agent definitions |
| Per-feature knowledge packages | **PMOS** (`packages/available/revenue-cloud-*/`) | PM-authored feature context, one package per area |

## The Mechanism

### Manifest (this repo)

`.claude/skill-manifest.yml` (repo-relative; resolve via `$FOUNDATIONS_REPO_ROOT` env var or the sibling-directory fallback documented in `scripts/ai/skill_manifest.py`).

Declares:
- Foundations skills available to PMOS consumers (id, path, brief). A skill PMOS
  consumes (non-empty `consumed_by_pmos`) carries a generated `version`, copied
  from its SKILL.md metadata; optional `visibility` (only `public` here),
  `home` and `ssot_domain` are hand-kept. The manifest header defines them.
- `foundations.condensations`: files that condense a canonical source (the
  SFDMU v5 rules in `AGENTS.md` and two Cursor rules condense the
  `sfdmu-data-plans` skill)
- Foundations grounding artifacts (ERD, Help mirror, qb-scenario, API reference)
- Local-path hints for the consumer (env vars + fallback paths)

### Resolver

`scripts/ai/skill_manifest.py` — small Python helper:

```python
from scripts.ai.skill_manifest import load_manifest, resolve_grounding

m = load_manifest()
qb = resolve_grounding(m, repo='foundations', key='qb_scenario')
# qb is a Path object (or None if Foundations clone can't be found)

if qb:
    text = qb.read_text()
```

### CLI diagnostics

```bash
python scripts/ai/skill_manifest.py --check
python scripts/ai/skill_manifest.py --list-skills foundations
python scripts/ai/skill_manifest.py --list-skills pmos
```

## When to Use the Manifest

### From Foundations skills consuming PMOS content

| Scenario | Example |
|---|---|
| Generate a release-aware demo script | `qb-demo-script` skill reads PMOS `demo-script` for narrative voice; grounds records on Foundations qb-scenario-reference |
| Author per-release enablement | `release-enablement` reads PMOS PRDs to know what features are coming |
| Plan a data plan update | (planned) `apply_pmos_data_plan_update` reads PRD frontmatter `proposed_data_plan_changes:` and produces a draft SFDMU plan diff |
| Build trailhead module scripts | (planned) read PMOS `demo-script` patterns; ground records on Foundations |

### From PMOS skills consuming Foundations content

| Scenario | Example |
|---|---|
| Author a PRD that cites real schema | `prd` skill reads Foundations ERD via resolver instead of stale narrative summaries |
| Generate a demo script with real records | `demo-script` reads Foundations qb-scenario-reference instead of inventing records |
| Author release notes against actual ship state | `release-notes` reads Foundations Help mirror diff between releases |
| Cite real API endpoints | `technical-review` reads Foundations `rlm-business-apis` skill instead of stale v61.0 examples in PMOS `context/ARCHITECTURE.md` |

## The Working Example

Foundations' `qb-demo-script` skill (shipped in Release 262) auto-generates the QuantumBit demo canvas grounded entirely on canonical Foundations sources (ERD, Help mirror, qb-scenario-reference, feature-index). Output at `docs/enablement/264/qb-demo-script.md` (the 262 draft, relabeled to 264 on 2026-10-29).

- **Today (standalone):** Works whether or not PMOS is present
- **With manifest fully wired:** Optionally invokes PMOS `presentation` for narrative-voice polish; PMOS `sales-enablement` for battle-card companion. None of those are dependencies — they're upgrades.

## What's Shipped, What's Not

### Shipped (Foundations side)
- ✅ `.claude/skill-manifest.yml` — Foundations declarations
- ✅ `scripts/ai/skill_manifest.py` — resolver
- ✅ `scripts/ai/generate_skill_manifest.py` — writes each Foundations skill entry's id, path, version, min_door, full_doors, mcp_measured, org_needs, sub_skills and related_skills from the skill tree, and each skill's Needs line and org needs block
- ✅ `qb-demo-script` skill — first proof-of-pattern consumer

### In progress
- 🟡 PMOS-side manifest YAML (drafted at `.agents/artifacts/topics/pmos-integration/pmos-side-manifest-draft.md`, pending PMOS maintainer review)
- 🟡 PMOS-side hygiene fixes (drafted at `.agents/artifacts/topics/pmos-integration/pmos-tier-0-hygiene-ask.md`)

### Not yet built
- Per-skill PMOS opt-in PRs (one PR per skill that PMOS chooses to upgrade)
- `apply_pmos_data_plan_update` Foundations skill (planned)
- `proposed_data_plan_changes:` PRD frontmatter convention (needs alignment between the two repos' maintainers)
- CI gate that checks both repos' manifests stay in sync (Phase 6.3.5)

## Validation Checks

This skill reads and writes no org. Offline checks:

```bash
python scripts/ai/skill_manifest.py --check              # clone discovery; says which env var to set
python scripts/ai/skill_manifest.py --list-skills foundations
python scripts/ai/generate_skill_manifest.py --check     # .claude/skill-manifest.yml matches the skill tree
python tests/test_skill_manifest_audit.py
```

Review: no PMOS content is copied into this repo, no URL for the private PMOS repo is added
to the public manifest, and nothing is proposed-but-unbuilt in a Foundations skill (Quick Rules 1, 4).

## Related Artifacts

- The PMOS skills brief in the private artifacts repo (`topics/skills/`) — briefing on the integration plan
- `.agents/artifacts/topics/pmos-integration/rlm-base-dev-and-pmos-research.md` — owner/purpose comparison
- `.agents/artifacts/archive/2026/ssot-audit-inputs/integration-claim-validation-pmos.md` — line-by-line validation of pmos-analysis claims
- `.agents/artifacts/topics/pmos-integration/pmos-side-manifest-draft.md` — proposed PMOS-side YAML (PMOS maintainer review pending)
- `.agents/artifacts/topics/pmos-integration/pmos-tier-0-hygiene-ask.md` — prioritized PMOS-internal hygiene
- `.agents/artifacts/archive/2026/skills-analysis-inputs/skills-pmos-distribution.md` — how PMOS's package system works (and doesn't ship skills today)
- `.agents/artifacts/archive/2026/skills-analysis-inputs/skills-pmos-enablement.md` — enablement-cluster integration plan
- `.agents/artifacts/archive/2026/ssot-audit-inputs/ssot-pmos-comprehensive-reaudit.md` — comprehensive single-source-of-truth audit
- `.claude/skill-manifest.yml` — the actual manifest

## Future Direction (Not Asks)

The integration brief also surfaces a longer-term direction: **CX authoring directly into PMOS, with PMOS-published content becoming the upstream that Foundations mirrors.** PMOS's `doc-downloader` skill already pulls from Google Docs / Confluence / Quip / Slack / generic webpages — the `consumption` half of upstream-authoring is built. The `publish-back` half (PMOS → Help portal directly, or PMOS → CX docs system → Help) is genuinely net-new and would require PMOS + CX team coordination — explicitly not in scope for this skill.

The manifest pattern is agnostic to where content is canonically authored; entries shift over time as ownership evolves. The wire stays the same.
