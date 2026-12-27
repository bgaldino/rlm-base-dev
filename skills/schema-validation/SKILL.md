---
name: schema-validation
description: >-
  Refresh and certify the ERD, diff schemas across releases, and tell real platform
  fields from custom ones. Use when refreshing erd-data.json after a release, certifying
  a release upgrade, removing orphan or artifact fields, or checking whether a field
  belongs to Revenue Cloud or another cloud; sources are live orgs and the platform's
  schema definitions (internal access). Looking up objects or writing SOQL: revenue-cloud-data-model.
metadata:
  area: builds
  title: "Schema Validation"
  router: "Validate / refresh / certify the ERD against orgs and the platform's schema definitions"
  min_door: "workstation"
  full_doors: "build"
  org_needs: "none"
---

# Schema Validation & ERD Refresh

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: the `sf` CLI or Python, and the repository files a step names (plugin or clone). To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

End-to-end workflow for keeping `docs/erds/erd-data.json` aligned to canonical Revenue Cloud platform schema. The ERD is the grounding source for every AI agent working in this repo — its quality directly determines AI accuracy.

## Quick Rules

1. **The ERD reflects PLATFORM schema only.** Custom fields (any `__c` suffix, including project `RLM_*__c` and managed-package fields) are excluded by every validator and extraction script. Don't override this.
2. **Always cross-validate against TWO orgs** when classifying orphan fields — a field present in one org but absent in another is feature-gated, not removed. Hold the **release** constant and let the **shapes differ** (`ent` + `pde`, feature on + off): `find_orphans` keeps a field present in *any* queried org, so a second org can only rescue fields from deletion, never accuse one, and a same-shape pair corroborates nothing. Absence is never positive evidence of removal; see DO NOT #1.
3. **Verify against the platform's schema definitions** (internal access) before bulk-removing fields. The validators surface candidates; the definitions confirm ground truth. When a release has no definitions yet (pre-GA), a live org is the only ground truth, and the previous release's verification carries forward unchanged rather than being re-run. For 264: no definitions existed at the 2026-08 refresh; 264 schema definitions became available on 2026-11-24, but no 264 verification pass has been run against them.
4. **Use `prepare_rlm_org`-built scratch orgs.** The 2026-08-15 264 refresh used two of them; the committed `264-schema.json` is a later capture of one fresh 264 default build (2026-11-29). Diff against the previous release's *committed* snapshot (for 264, `scripts/erd/schema_diff/262-schema.json`), not a live old org, so the baseline is the previous refresh's own capture.
5. **All schema diff scripts default to skipping custom fields**. Pass `--include-custom` only for project-internal tooling that needs to see deployed `RLM_*__c` fields.

## DO NOT

1. **DO NOT** treat org absence as proof of removal, and **DO NOT** classify orphans from a single org. Two rules that pull in opposite directions, because `find_orphans` unions fields across orgs (`present_in_any`) so adding an org can only ever *shrink* the orphan set:
   - **Release: hold it constant.** A field added in 264 is absent from a 262 org for reasons unrelated to removal, and 262's extra fields aren't the ERD's subject. A cross-release second org is worse than one org.
   - **Shape: do NOT hold it constant.** Two `ent` orgs cannot disagree about a field gated out of `ent`, so the pair corroborates nothing while reading as if it did. Prefer complementary shapes.
   - **Ceiling on the whole method:** a feature that *neither* org enables looks removed in both, however many orgs you add. The release diff has the same ceiling: it compares two captures, so a field whose feature the target build has off reads as removed. Positive evidence is the platform's schema definitions, or a diff removal that passes Workflow A step 4b's test. Require one for every listed field before `--aggressive --apply`; absence is a candidate filter, not a verdict.

   The 2026-08-15 264 refresh used two **Enterprise** orgs, a pair that could not disagree. It deleted nothing on that basis, but don't cite it as the model for aggressive removal.
2. **DO NOT** use `techido-260` or other ad-hoc orgs for baseline — only fresh `prepare_rlm_org` builds.
2a. **DO NOT** trust `validate_erd_against_org.py --patch` to remove a retired field. It adds fields and corrects existing ones, but never deletes a field: `patch_erd` always returns 0 for `fields_removed`, and `main` does not print it. Remove retired fields in Workflow A step 4b.
3. **DO NOT** assume a field is a PDF artifact just because it's missing from one org. Verify against the platform's schema definitions.
4. **DO NOT** remove orphan fields without producing a backup (`erd-data.json*.bak`) and a removal report.
5. **DO NOT** run `--patch` followed immediately by `--apply --safe-only` without inspecting candidates — review the orphan-candidates report first.

## Tooling Map

| Script | Purpose | Output |
|---|---|---|
| `scripts/erd/validate_erd_against_org.py` | Diff ERD against a single org (find missing fields/relationships, find orphans) | `--report <path>` (use `/tmp`) |
| `scripts/erd/schema_diff/extract_schema.py` | Extract full schema from one org as JSON | `scripts/erd/schema_diff/<release>-schema.json` |
| `scripts/erd/schema_diff/diff_schemas.py` | Diff two schema JSONs (one release against the next) with optional SFDMU plan impact analysis; reports are generated, but a committed one may hold manual caveats that regeneration destroys, as `262-vs-264-diff.md` does (`release-refresh.md` step 3) | `scripts/erd/schema_diff/<old>-vs-<new>-diff.md` |
| `scripts/erd/cleanup_orphan_erd_fields.py` | Classify orphans (pdf_artifact / documented / documented_rel) and optionally remove | `docs/erds/orphan-candidates*.md` |
| `scripts/erd/cleanup_erd_data.py` | Fix data-quality issues in ERD (typos, wrong types, missing domainShort) | In-place patch |
| `scripts/erd/erd_reconcile.py` | The one place that decides what an org (live or snapshot) says about a field the ERD already has; `normalize` fixes spelling only (no org). Used by `validate_erd_against_org.py` for both the report and `--patch` | `docs/erds/data/*.json` |
| `scripts/erd/sf_describe.py` | The one `sf sobject describe` the ERD scripts share: returns the describe, `None` only for the platform's not-found answer, and raises `DescribeError` after retries for any other failure. `validate_erd_against_org.py`, `cleanup_orphan_erd_fields.py` and `extract_schema.py` exit 1 and write nothing on an errored describe; tested by `tests/test_erd_validator_describe.py` (pr_gate `erd_validator_describe`) | none |
| `scripts/erd/erd_schema.py`, `docs/erds/schema/*.json` | JSON Schemas for the shards, `_meta` and `relationships`; `erd_shards.py check` enforces them (field `type` vocabulary, flag spelling, relationship types) | none |
| `scripts/erd/build_mermaid.py` | Generates the ten `docs/erds/*.mermaid` files from `erd-data.json`; `--check` fails on stale output | `docs/erds/*.mermaid` |
| `tests/test_erd_field_gate.py` | Offline gate (pr_gate `erd_field_gate`): fields against the snapshot, schemas, Mermaid, viewer payload, each with a negative control | none |
| `scripts/erd/erd_shards.py` | `docs/erds/data/` holds per-domain shards (objects plus a provenance stamp), `relationships.json` and `_meta.json`; `erd-data.json` is their composition and stays committed so `query_erd.py` and `build_erds.py` read it unchanged. `check` fails when they disagree, or a stamp key is missing. Every ERD writer (`--patch`, `--add-objects`, the cleanup scripts) calls its `save()`; after a hand edit run `split`. The Contracts extension stays a separate file: it has its own metadata, is merged at load time and is verified from its own snapshot | `docs/erds/data/*.json` |
| `scripts/erd/build_erds.py` | Regenerate interactive HTML from `erd-data.json` | `docs/erds/revenue-cloud-erd.html` |
| `scripts/erd/orphan_batch_helper.py` | Batch workflow helper (prepare/apply/validate cycles) | Multiple |
| `scripts/ai/query_erd.py` | Query ERD content (describe/relationships/domain/path/search) | Stdout |
| `scripts/audit_data_plans.py` | Audit every tracked SFDMU plan against a release's describe (unknown fields, restricted picklist values, required fields, dead columns, new fields). Runbook: [`release-data-plan-audit.md`](references/release-data-plan-audit.md) | Markdown/JSON report; `<release>-plan-describe.json` snapshot |

### Contracts CLM extension

The Revenue Cloud release-diff baseline stays in `docs/erds/erd-data.json`; the CLM objects stay in a separate file,
`docs/erds/contracts-erd-data.json`, which the viewer merges with it. Read
[`contracts-clm-extension.md`](references/contracts-clm-extension.md) before refreshing it for a later release: why it is
separate, the extract command with its object list, and the second-org cross-check to run before updating the snapshot.
Keep CLM diffs out of the release baseline until a previous-release CLM snapshot with the same object selection exists.

## Common Workflows

### A. Refresh ERD after a release upgrade

Read [`release-refresh.md`](references/release-refresh.md) before you run a refresh: every command with its options, the
262 → 264 worked example (it defines the org-alias placeholders), why steps 1 and 5 want opposite org pairs, and the
count sweep. In order:

1. Build TWO scratch orgs of the SAME shape on the target release, through the build harness (`AGENTS.md` DO NOT 10),
   each with its own `--run-id`, and `--keep-orgs`.
2. Run `extract_schema.py` on both and confirm they agree field-for-field before trusting either; a difference is org
   noise, not schema, so resolve it first. Pass no object flag, and do NOT pass `--all-objects` (it fails with
   `EXCEEDED_ID_LIMIT`). Capture from an org with no custom objects, or polymorphic `refersTo` lists name them. Commit
   only ONE snapshot per release.
3. Run `diff_schemas.py` against the PREVIOUS release's committed snapshot, not a live old org. If the pair's report is
   committed, write to `/tmp`: `--report` overwrites its manual caveats.
4. Put the release in `metadata`, then change the ERD:
   - **4a. Additions:** `validate_erd_against_org.py --org <alias> --patch`. The ERD gains a new object only through
     `--add-objects` with `--add-domain`, never by hand, after you confirm the object in the live org. Scope is the
     owner's call: an object that belongs to an adjacent cloud is recorded in the diff report, not added.
   - **4b. Removals:** `--patch` will NOT do these. The diff's `removed` list holds candidates, not retirements: test
     each with [the retired-or-gated test](references/release-refresh.md#tell-a-retired-field-from-one-the-capture-lacks)
     and keep any you cannot settle. Back up first, delete only the confirmed ones AND their `relationships` rows, and
     recompute `stats`. The 262 → 264 diff lists 14: 8 retired (already deleted), 6 tax fields that stay.
5. List orphans with `cleanup_orphan_erd_fields.py --dry-run`. Unlike step 2 this wants COMPLEMENTARY shapes: add a
   differently shaped org of the same release, or treat the output strictly as candidates and confirm each by step
   4b's test or the platform's schema definitions.
6. Finish `metadata` (4b's kept fields go in `note`), run `erd_shards.py split`, then `build_erds.py`.
7. Re-run step 4a WITHOUT `--patch`. Done means: gaps 0, missing fields 0, missing relationships 0, and orphans reduced
   by exactly the fields you deleted (those 4b kept stay listed).

Then sweep old figures from the **four** docs that restate them (`docs/erds/README.md`,
`skills/revenue-cloud-data-model/SKILL.md`, `scripts/ai/README.md` and this file; both skills' `references/` too,
not dated history like `verification-history.md`): grep the outgoing numbers, then run
`python tests/test_erd_doc_counts.py`, which gates part of it. **A domain's object count and a diagram's entity count
are different numbers**; never read one off the other.

Read [`reconcile-behaviour.md`](references/reconcile-behaviour.md) before any `--patch` run, or when a describe errors
or reads not found: what `--patch` corrects (existing fields too), retries, aborts and evidence. Its rules:

- Run a live reconcile as a System Administrator on a full build of the release: a restricted user's run records that
  user's access as schema.
- An object whose describe errors makes the run exit 1 and `--patch` writes nothing; so does an `Account` canary that
  reads not found. The orphan cleanup and the schema extractor refuse the same way.
- `description` is not reconciled. Removing a retired `refersTo` target, or narrowing a wrongly polymorphic list, is a
  hand edit.
- `cascadeDelete: false` is not evidence that a required reference is a Lookup; it keeps its ERD value.
- `refersTo` must match an ERD node key exactly, case included, or traversal stops silently. Never normalise casing by
  pattern: `PriceBookRateCard` has a capital B, `Pricebook2` does not.

### B. Verify a single field's ownership against the platform's schema definitions

When you need to know whether a field is real RC, real other-cloud, or a PDF artifact:

```text
# 1. Find the entity's platform definition for the release (internal access).
# 2. Read that file.
# 3. Look for fields gated by an org setting or an API-access check
```

The release's platform definition is the canonical truth for what fields exist on a Revenue Cloud entity.

### C. Batch-process a long orphan list

Use `scripts/erd/orphan_batch_helper.py` to iterate through orphan classification:

```bash
# Prepare next batch input (top 20 by orphan count); written under the system temp folder
# unless --output-dir says otherwise.
python scripts/erd/orphan_batch_helper.py prepare --batch 4 --size 20

# Dispatch researcher with the input JSON, merge findings into
# .agents/artifacts/topics/orphan-fields/orphan-field-ownership.json (in the private clone; without it,
# keep the file elsewhere and pass --ownership-json <path> to apply), then:
python scripts/erd/orphan_batch_helper.py apply --batch 4

# Re-validate and produce the next orphan report. --orgs is REQUIRED, has no default,
# and rejects a repeated alias: pass two distinct orgs on the target release with
# complementary shapes. It used to default to a 260/262 pair, so this command silently
# classified orphans against the wrong release.
python scripts/erd/orphan_batch_helper.py validate --batch 4 \
  --orgs <sf_alias_ent>,<sf_alias_pde>
```

## The Three Orphan Classifications

When the validator finds a field in `erd-data.json` that isn't in the org, classify it:

| Class | Meaning | Action |
|---|---|---|
| **A — RC feature-gated** | Field IS declared in an RC-related schema module (billing, usage) gated by an org setting or API-access check that's not enabled in this org | **KEEP** — document as feature-gated. Field is canonical RC schema. |
| **B — Other-cloud** | Field IS declared but in a non-RC schema module (for example field service fields like `Asset.Availability`) | Decide: keep as cross-cloud documentation, OR remove if ERD is RC-only. |
| **C — PDF artifact** | Field is NOT declared in any platform schema definition (PDF chapter sweep, `*Id` self-reference, related-list column, enum value, typo) | **REMOVE** — pollutes ERD without being real schema |

The standard `safe_only` mode of `cleanup_orphan_erd_fields.py` only removes class C (and only if `description` is empty AND `refersTo` is null). For class A/B and class C with descriptions, manual review against the platform's schema definitions is required.

## Common Pitfalls

Read [`orphan-pitfalls.md`](references/orphan-pitfalls.md) while you classify, before you call a field an artifact or
remove one: the chapter-sweep signature (20+ orphans on an entity with 4-10 real fields), self-`Id` suffixes, sibling
pollution, the DRO definition and runtime pairs (don't conflate them), polymorphic
lookups and casing. **Always keep** currency-conversion fields (`*CnvAmount`, `*CnvRate`, `*CnvDate`, `*IsoCode`): they
are canonical RC schema, gated by invoicing or multi-currency.

## What Was Verified

**264 (2026-11-29).** `scripts/erd/schema_diff/264-schema.json` was re-captured with
`extract_schema.py` from one fresh 264 default build: 256 objects, 3,958 fields, `cascadeDelete`
recorded (false on every field). Reconciled against it, the ERD holds 265 objects, 4,290 fields,
1,111 relationships; the nine ERD objects the capture lacks are gated by an org setting and carry
`gatedBy` [Repo: docs/erds/erd-data.json] [Repo: scripts/erd/schema_diff/264-uncovered-objects.txt].
The count fell from 4,291 because `AssetTag` was reworked: two fields read wrongly from a PDF were removed,
`Type` was added, and `ItemId`, `Name` and `TagDefinitionId` were retyped from the dev guide and the
traced platform behaviour; those rows are not describe-verified.

Read [`verification-history.md`](references/verification-history.md) before you rely on the 2026-08-15 or 262 refresh:
what each verified, repaired and carried forward.

## Validation Checks

The org-facing tools here only read an org (describe and metadata queries); they write the ERD
files in the repo, never the org.

- Offline gate against the committed snapshot: `python scripts/erd/validate_erd_against_org.py --snapshot scripts/erd/schema_diff/264-schema.json`
  (no `--patch`) reports fields and relationships missing from the ERD as 0, objects with gaps 0
  and casing differences 0. The remaining "ERD fields not in org" are the documented feature-gated
  baseline in `docs/erds/validation-report.md`: compare, do not zero them.
- `python tests/test_erd_field_gate.py` and `python tests/test_erd_doc_counts.py` pass.
- After any `--patch` or `--apply`, `git diff --stat docs/erds/` shows only the files you meant to
  change, and the candidates report was read before `--apply --safe-only`.
- A field removal is backed by the platform's schema definitions (Workflow B) or step 4b's test, not by absence alone.

## Related

- [`release-data-plan-audit.md`](references/release-data-plan-audit.md) — read at the start of a release, or before calling a data plan audited for it: snapshot, audit, triage
- `revenue-cloud-data-model` skill — the data model itself
- `sfdmu-data-plans` skill — uses the ERD to validate plan CSVs
