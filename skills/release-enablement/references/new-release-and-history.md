# Adding a Release, and This Skill's History

Read the first two sections when a new release needs its release notes and Help captured. Read the rest to
learn which release files the repo keeps, or when a convention or a capture method changed. Moved from
[`SKILL.md`](../SKILL.md).

## Adding a release to the snapshot tool

For a new release, add it to `scripts/doc_snapshot/presets.yaml` with `bootstrap`, which copies every preset from an existing release. These commands write into the copy of the repository that holds the tool, so run them in a clone: the next update of a plugin install replaces what they wrote.

```bash
PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot bootstrap --from 264 --to 266 --release-name "Spring '27"
PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot help --release 266 --area all --mode discover
```

Bootstrap rewrites each `output_dir` and drops the `expect_min_articles` floors. Re-set the `release_notes` floor once you have seen the new release's discovered count, so a partial capture still fails. Options, output layout and refresh rules are in the [snapshot tool README](../../../scripts/doc_snapshot/README.md). Before the tool existed, release notes were captured by hand (260's `release-notes-pricing.md`, since removed).

## Capturing the release notes

These commands write into the copy of the repository that holds the tool, so run them in a clone: the next update of a plugin install replaces what they wrote.

```bash
PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot help --release 264 --area release_notes              # captures docs/salesforce/264/release-notes/
PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot help --release 264 --area release_notes --mode refresh
```

## What the repo keeps

The repo keeps the current and previous release's corpora only, so the 260 feature index and release notes were removed. The 260 exercises and the 262 feature index were also removed; the 262 Help and developer-guide captures under `docs/salesforce/262/` remain. The 260 billing Help preset still exists (`PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot list`).

## Change Log

- **2026-05-06** — Skill created during 260 Salesforce Pricing pilot. Captured workflow, source inventory pattern, frontmatter schema, Chrome MCP shadow-walk for Help portal extraction.
- **2026-05-06** — Restructured for Two-Tier Model after 260 catalog completion (10 area drafts done). Master exercises become source of truth at `docs/enablement/master/`; per-release extracts are filtered views. Added QB Scenario Reference as a required authoring input. Customer accounts canonicalized to `scratch_data` (Infinitech + Global Media). Pricing-feature mapping (Bundle/Attribute/Volume) onto QB-COMPLETE and constraint-engine semantics (Port/Type) for QB-QRack-750 documented in QB Scenario Reference.
- **2026-09-30** — Release-note capture now uses the `snapshot_revenue_release_notes_{version}` CCI task (`subtree_only`) in place of the manual Chrome MCP shadow-walk; the 264 index is cross-referenced against `docs/salesforce/264/release-notes/` in its **Release-Note Cross-Reference** section.
- **2026-10-02** — The snapshot CCI tasks were replaced by the standalone `scripts/doc_snapshot` CLI; release-note capture is now `PYTHONPATH="<skill_dir>/../.." python -m scripts.doc_snapshot help --release {version} --area release_notes`, and a new release is added with its `bootstrap` subcommand.
