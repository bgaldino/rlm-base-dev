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
---

# Schema Validation & ERD Refresh

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: the `sf` CLI or Python, and the repository files a step names (plugin or clone). To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

End-to-end workflow for keeping `docs/erds/erd-data.json` aligned to canonical Revenue Cloud platform schema. The ERD is the grounding source for every AI agent working in this repo — its quality directly determines AI accuracy.

## Quick Rules

1. **The ERD reflects PLATFORM schema only.** Custom fields (any `__c` suffix, including project `RLM_*__c` and managed-package fields) are excluded by every validator and extraction script. Don't override this.
2. **Always cross-validate against TWO orgs** when classifying orphan fields — a field present in one org but absent in another is feature-gated, not removed. Hold the **release** constant and let the **shapes differ**: `find_orphans` keeps a field present in *any* queried org, so a second org can only rescue fields from deletion, never accuse one. That makes complementary shapes (`ent` + `pde`, feature on + off) the only pairing that can actually disprove an orphan, and a same-shape pair worthless — it cannot disagree, so "two orgs agreed" is not corroboration. Absence is never positive evidence of removal either way; see DO NOT #1.
3. **Verify against the platform's schema definitions** (internal access) before bulk-removing fields. The validators surface candidates; the definitions confirm ground truth. When a release has no definitions yet (pre-GA), a live org is the only ground truth, and the previous release's verification carries forward unchanged rather than being re-run. For 264: no definitions existed at the 2026-08 refresh; 264 schema definitions became available on 2026-11-24, but no 264 verification pass has been run against them.
4. **Use `prepare_rlm_org`-built scratch orgs.** The 2026-08-15 264 refresh used two of them — `<merged-org-alias>` and `<fresh-org-alias>`; the committed `264-schema.json` is a later capture of one fresh 264 default build (2026-11-29) — and each diffed against the *committed* `scripts/erd/schema_diff/262-schema.json` rather than a live 262 org, so the baseline is byte-identical to what the previous refresh was built from.
5. **All schema diff scripts default to skipping custom fields**. Pass `--include-custom` only for project-internal tooling that needs to see deployed `RLM_*__c` fields.

## DO NOT

1. **DO NOT** treat org absence as proof of removal, and **DO NOT** classify orphans from a single org. Two rules that pull in opposite directions, because `find_orphans` unions fields across orgs (`present_in_any`) so adding an org can only ever *shrink* the orphan set:
   - **Release: hold it constant.** A field added in 264 is absent from a 262 org for reasons unrelated to removal, and 262's extra fields aren't the ERD's subject. A cross-release second org is worse than one org.
   - **Shape: do NOT hold it constant.** Two `ent` orgs cannot disagree about a field gated out of `ent`, so the pair corroborates nothing while reading as if it did. Prefer complementary shapes.
   - **Ceiling on the whole method:** a feature that *neither* org enables looks removed in both, however many orgs you add. Positive evidence of removal is the release diff (present in the N−1 snapshot, absent in N) or the platform's schema definitions. Require one of those before `--aggressive --apply`; org absence is a candidate filter, not a verdict.

   The 2026-08-15 264 refresh used two orgs, both **Enterprise** — a same-shape pair, so its orphan verdicts rest on orgs that could not disagree. Nothing was deleted on that basis (the 8 retirements came from the release diff; the remaining 58 at that pass were kept and classified), but don't cite that pass as the model for aggressive removal.
2. **DO NOT** use `techido-260` or other ad-hoc orgs for baseline — only fresh `prepare_rlm_org` builds.
2a. **DO NOT** trust `validate_erd_against_org.py --patch` to remove anything. It only **adds** — `patch_erd` never increments its `fields_removed` counter, so the `0` that `main` prints for it is unconditional, not a finding. Fields the release retired have to be removed deliberately (see Workflow A step 4b).
3. **DO NOT** assume a field is a PDF artifact just because it's missing from one org. Verify against the platform's schema definitions.
4. **DO NOT** remove orphan fields without producing a backup (`erd-data.json.bak.*`) and a removal report.
5. **DO NOT** run `--patch` followed immediately by `--apply --safe-only` without inspecting candidates — review the orphan-candidates report first.

## Tooling Map

| Script | Purpose | Output |
|---|---|---|
| `scripts/erd/validate_erd_against_org.py` | Diff ERD against a single org (find missing fields/relationships, find orphans) | `docs/erds/validation-report.md` |
| `scripts/erd/schema_diff/extract_schema.py` | Extract full schema from one org as JSON | `scripts/erd/schema_diff/<release>-schema.json` |
| `scripts/erd/schema_diff/diff_schemas.py` | Diff two schema JSONs (one release against the next) with optional SFDMU plan impact analysis; reports carry an auto-generated banner, so regenerate rather than hand-edit them. Exception: `262-vs-264-diff.md` carries manual corrections that regeneration destroys; re-apply them from git history (see its caveat) | `scripts/erd/schema_diff/<old>-vs-<new>-diff.md` |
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

The Revenue Cloud release-diff baseline stays in `docs/erds/erd-data.json`.
The viewer merges that dataset with `docs/erds/contracts-erd-data.json`, whose
48-object describe union is preserved in `scripts/erd/schema_diff/264-clm-schema.json`.
The extension is separate because the committed 262 snapshot did not select
this CLM object set; adding those keys to a 264-only diff would make older CLM
objects look like release additions. The current 264 snapshot is cross-checked
against four API v68.0 prepared Enterprise orgs, with feature-gated visibility
differences recorded in its metadata.

For a later CLM release, keep the object selection stable and release-aligned:

```bash
python scripts/erd/schema_diff/extract_schema.py --org <prepared_alias> \
  --objects scripts/erd/schema_diff/clm-object-list.txt \
  --output /tmp/<release>-clm-schema.json
```

Cross-check the same-release extract in a second prepared org and compare the
schema before updating the committed snapshot. For feature-gated fields, use a
complementary org shape where available and union only positively observed
fields/targets; absence alone does not prove retirement. Update the extension
data from the reviewed snapshot, then run `python scripts/erd/build_erds.py` to
refresh the combined viewer. Keep these CLM diffs separate from the 262→264
Revenue Cloud baseline until there is a previous-release CLM snapshot with the
same explicit object selection.

## Common Workflows

### A. Refresh ERD after a release upgrade

Worked example: the 262 → 264 refresh as run on 2026-08-15, with placeholder org aliases
(substitute your own; the committed snapshot is now a later single-build capture). The SF CLI
aliases `<merged-org-alias>` and `<fresh-org-alias>` are `rlm-base__<merged-cci-alias>` and
`rlm-base__<fresh-cci-alias>`, where each CCI alias is the `org_alias` the build harness
records for the build below, in `.harness/runs/<run_id>/scenarios/<scenario_id>/checkpoint.json`
(for the first build, `.harness/runs/erd-merged/scenarios/ent-default/checkpoint.json`).
`diff_schemas.py` needs **Python 3.10+** (it uses `X | None` annotations), so run these with
the interpreter CumulusCI is installed under, not a 3.9 system Python.

```bash
# 1. Build TWO scratch orgs of the SAME shape on the target release.
#    Same shape is what step 2 needs: it is an equality check on the extraction, and
#    it is only meaningful if both orgs expose the same feature set.
#    Step 5 (orphan classification) wants the opposite — see the note there. The two
#    checks have genuinely different requirements; a same-shape pair satisfies one.
#    Build through the harness (AGENTS.md DO NOT 10): one scenario twice, each with its
#    own --run-id, so the two orgs get distinct aliases.
python scripts/build_harness/harness.py run --scenario ent-default --run-id erd-merged --keep-orgs
python scripts/build_harness/harness.py run --scenario ent-default --run-id erd-fresh --keep-orgs

# 2. Extract from both, then confirm they agree field-for-field before trusting either.
#    Pass no object flag: the default reads the list from erd-data.json. Do NOT pass
#    --all-objects — it fails with EXCEEDED_ID_LIMIT (EntityDefinition has no queryMore).
#    Only ONE snapshot is committed per release; the second stays in /tmp by design.
python scripts/erd/schema_diff/extract_schema.py --org <merged-org-alias> \
  --output scripts/erd/schema_diff/264-schema.json
python scripts/erd/schema_diff/extract_schema.py --org <fresh-org-alias> \
  --output /tmp/264-crossval.json
# any object/field difference between the two is org noise, not schema — resolve it first
# 264 result (2026-08-15): 254 objects / 3,913 fields each, 0 differences; the committed
# snapshot is a later single-build capture (2026-11-29): 256 objects / 3,958 fields

# 3. Diff against the PREVIOUS release's committed snapshot (not a live old org)
python scripts/erd/schema_diff/diff_schemas.py \
  --baseline scripts/erd/schema_diff/262-schema.json \
  --target scripts/erd/schema_diff/264-schema.json \
  --report scripts/erd/schema_diff/262-vs-264-diff.md \
  --json scripts/erd/schema_diff/262-vs-264-diff.json \
  --impact

# 4a. Additions: patch what the org has and the ERD lacks
python scripts/erd/validate_erd_against_org.py --org <merged-org-alias> --patch \
  --report docs/erds/validation-report.md

# 4a'. New objects: the ERD only ever gains objects through this, never by hand.
#     Find candidates offline: `diff_schemas.py` lists `objects_discovered_added` (names
#     other objects point at via `referenceTo` in the target snapshot and not in the
#     baseline; a lower bound). Confirm the object in the live org, then:
python scripts/erd/validate_erd_against_org.py --org <sf username> \
  --add-objects QuoteLineItemRecipient,OrderItemRecipient \
  --add-domain "Transaction Management (Core Object)"
#     It describes the objects, writes entries and edges in the ERD's shape and keys
#     them by the platform's own spelling. Run the --patch pass over them afterwards
#     (a compound address field is picked up that way), then build_erds.py and the
#     count test. Scope is the owner's call: an object that belongs to an adjacent
#     cloud is recorded in the diff report, not added.

# 4a''. Offline repair/gate with no org (reconciles existing fields from the snapshot):
#     python scripts/erd/validate_erd_against_org.py --snapshot scripts/erd/schema_diff/264-schema.json --patch \
#       --uncovered-file scripts/erd/schema_diff/264-uncovered-objects.txt
#     python tests/test_erd_field_gate.py

# 4b. Removals: --patch will NOT do these. Take the diff's `removed` list, delete
#     those fields AND their `relationships` rows, and recompute `stats`.
#     Back up first — `docs/erds/erd-data.json.bak*` is gitignored.

# 5. Orphans across both orgs — expect the previous release's documented
#    feature-gated/cross-cloud set to still be listed. Only entries that appear in
#    the diff's `removed` list are this release's doing.
#
#    Unlike step 2, this wants COMPLEMENTARY shapes. Orphans are unioned across orgs
#    (`present_in_any`), so the step-1 same-shape pair cannot disagree about a field
#    gated out of that shape — it produces a list, not a corroborated one. Either add
#    a differently shaped org of the same release, or treat the output strictly as
#    candidates and confirm each against the release diff / the platform's schema definitions. The 264 pass
#    did the latter: both orgs were Enterprise, so it removed only the 8 fields the
#    release diff independently showed gone and kept all 58 remaining candidates.
python scripts/erd/cleanup_orphan_erd_fields.py \
  --orgs <merged-org-alias>,<fresh-org-alias> \
  --dry-run --report docs/erds/orphan-candidates.md

# 6. Rewrite the whole `metadata` block (release, apiVersion, baseline*, source,
#    lastRefreshedOn, note), then regenerate the HTML
python scripts/erd/build_erds.py

# 7. Re-run step 4a WITHOUT --patch. Done means: gaps 0, missing fields 0,
#    missing relationships 0, and orphans reduced by exactly the release's removals.
```

Then sweep the figures out of the **four** docs that restate them —
`docs/erds/README.md`, `skills/revenue-cloud-data-model/SKILL.md`,
`scripts/ai/README.md`, and this file. All four carry object and field counts with no
generator behind them, so they go stale silently. The 262→264 refresh swept the first
two and this one and **missed `scripts/ai/README.md`**, leaving `query_erd.py stats`
printing 264 figures while its own README described 262 — so sweep by grepping the
outgoing numbers, not by walking a list from memory.

**Then run `python tests/test_erd_doc_counts.py`, which now gates part of that sweep.**
It pins the headline triple *and* the per-domain counts — the Domain Overview table in
`revenue-cloud-data-model/SKILL.md` and every `references/domains/*.md` headline — to
`erd-data.json`, plus `erd-data.json` against its own `stats` block so a stale
generator cannot certify the docs. The per-domain layer is what the manual sweep never
reached: at 264 the headline triple was correct in all seven places while 15 per-domain
counts under it were wrong — and not merely stale, since those counts are byte-identical at
`release/262`, so the refresh did not move them. Grepping the outgoing numbers could not
have caught that. Full account:
[`doc-consistency/references/erd-count-drift.md`](../doc-consistency/references/erd-count-drift.md).

All four docs above are covered, `scripts/ai/README.md` included — its citation wraps
mid-phrase (`263` / `objects, 4,292 platform fields, 1,050 verified relationship edges`),
so the check matches over a sliding window rather than per line, and **each site must
still state a triple**: asking only whether *any* site matched let that file carry wrong
numbers behind a reworded phrase and still pass. The Statistics bullet block in
`docs/erds/README.md` is covered too, in a separate layer, because bullets do not match
the triple pattern. What it does **not** cover is the other figures those files carry:
the org-describe pair (256 objects / 3,958 fields in the committed snapshot), the 1,148
reference-field total, and the orphan and gap baselines. Those still need the grep.

⚠ **A domain's object count and a diagram's entity count are different numbers.** The
mermaid inventories in `docs/erds/README.md` and `docs/erds/erd-quickstart.md` quote
entities *drawn* in a `.mermaid` file, which may fall short of its domain, match it
exactly, or exceed it where a diagram pulls in a node the data tags elsewhere. No fixed
ratio holds, so the inventories are gated against those files, not `erd-data.json`.
Conflating the two is what let both inventories keep the stale **domain** counts through
the very sweep that fixed those numbers elsewhere, in files that sweep already had open.

The count definition it enforces: a domain's objects are all objects carrying that
domain **including** the `(Core Object)` variants (the only reading that sums to the
headline), with `Advanced Approvals` folded into `Approvals` as `get_short_domain` does.
That definition is also why the tally is 15 and not the 13 first published: reading
Usage Mgmt's 22 as correct requires excluding the core variants, which contradicts it.

It reads only `erd-data.json` and the docs, so it is order-independent with respect to
re-validation — anywhere after `build_erds.py` is fine. `docs/erds/README.md` therefore
lists it at its step 5, one before re-validate, rather than last as here.

Two other things the same refresh had to fix by hand, worth checking rather than
assuming:

- **`--patch` now reconciles fields the ERD already has.** It used to be add-only at
  field granularity (a wrong `refersTo`, `relationshipName` or `type` survived every
  run, which left about 1,100 `type` contradictions). `erd_reconcile.py` now corrects
  `type`, the adjudicable `properties` flags (Create, Update, Nillable), `refersTo`,
  `relationshipName` and `relationshipType`, then re-syncs the `relationships` rows
  (a row survives only while its source field names its target; the resync covers the whole
  ERD) [Repo: scripts/erd/erd_reconcile.py]. A master-detail is never flattened without
  `cascadeDelete` evidence: a source that lacks it can only turn a nillable
  master-detail into Lookup [Repo: scripts/erd/erd_reconcile.py]. That a master-detail
  field is never nillable is the rule the code relies on [inferred]. `description` is not reconciled. The
  offline form is `--snapshot scripts/erd/schema_diff/264-schema.json --patch`;
  `tests/test_erd_field_gate.py` fails when any covered field disagrees with the
  snapshot. The 9 ERD objects the snapshot lacks are listed in
  `264-uncovered-objects.txt`; their PDF-derived metadata cannot be adjudicated
  offline (a describe from an org where they exist settles it). The committed snapshot is one
  `extract_schema.py` capture of a fresh 264 default build. It records `cascadeDelete` but reports it
  false on every one of its 3,958 fields, so it cannot settle a master-detail offline
  [Repo: scripts/erd/schema_diff/264-schema.json]; no sidecar file is merged over it
  [Repo: scripts/erd/erd_reconcile.py]. Its polymorphic `refersTo` lists name the org's custom
  objects only if the capturing org had any, so capture from an org with none. The Knowledge article
  types `Knowledge__ka` and `Knowledge__kav` do appear in them: they come with Lightning Knowledge, not
  with a custom object, so they stay [inferred]. A polymorphic field's
  targets depend on the org's features, so once the ERD lists more than one target the reconcile
  keeps the sorted union and a narrower describe never drops one, even a describe naming a single
  target; a single-target reference takes the source's sorted list. Removing a retired target, or
  narrowing a wrongly polymorphic list, is a hand edit [Repo: scripts/erd/erd_reconcile.py].
- **Who runs a live reconcile, and how its failures read.** `relationshipType` comes from the describe's
  `cascadeDelete` (Master-Detail when true; Lookup for a nillable reference; a required reference with
  `cascadeDelete: false` keeps its ERD value, because a fresh 264 default build reported false on
  every field it captured, master-detail-like ones such as `QuoteLineItem.QuoteId` included
  [Measured: 2026-11-29, 264, scratch, one fresh default build]), and the Create, Update and Nillable
  flags from `createable`, `updateable` and `nillable` [Repo: scripts/erd/erd_reconcile.py]. Describe
  reports `createable` and `updateable` for the running user, field-level security included
  [inferred], and a user without read access to an object got `NOT_FOUND` for it
  [Measured: 2026-11-19, 264, scratch, one org; decision-tables/references/refresh-permissions.md]. So
  run a reconcile as a System Administrator on a full build of the release; a restricted user's run records
  that user's access as schema. Only the platform's own answer counts as not found: an error named `NOT_FOUND`
  or `INVALID_TYPE`, or the message "The requested resource does not exist". Every other failure (timeout,
  dropped connection, output that is not JSON) is retried, three attempts with backoff by default
  (`--attempts`, `--timeout`), and an object still failing is listed as errored, apart from the not-found
  ones, on the console and in the report. An errored object makes the run exit 1 and `--patch` writes nothing;
  the orphan cleanup and the schema extractor refuse the same way [Repo: scripts/erd/sf_describe.py]. Before
  any scan each of the three describes `Account` once and aborts (exit 1, nothing written) when it reads not
  found, because an sf apiVersion above the org's or a user who cannot read objects makes REST answer
  not-found for every object; a login error named in `FATAL_NAMES` (`INVALID_SESSION_ID`, `NamedOrgNotFound`,
  `NoOrgFound`, `NoAuthInfoFound`) is not retried, and after the first one no further `sf` call is made
  against that org (beyond describes already in flight), so a session that expires mid-scan costs no call per
  object, while any other failure of the `Account` canary aborts after the retries (which name sf reports for
  an expired login is [Open: check by running the validator against an org whose login has expired]), and the
  cleanup also refuses when an org reads every object as not found, printing per-org not-found counts
  [Repo: scripts/erd/sf_describe.py `check_org`]. `--concurrency` defaults to 4 in all three because each
  describe is its own `sf` process [inferred]. An ERD object gated by an org setting carries `gatedBy` (and a
  `note` with its evidence) and is reported as absent as expected, not as missing; the nine objects a default
  264 build does not describe (tags, Field Service, asset sharing, price tracking, the pricing pilot and data
  translation) all carry one [Repo: docs/erds/erd-data.json]. `--verbose` and the report list each
  drifted field with its ERD and org values.
- **The Mermaid files are generated**, not maintained: `build_mermaid.py` writes them
  from `erd-data.json` (run by `build_erds.py`), and the gate fails on a stale file or an invalid comment line. A field key whose casing
  differs from the platform name is a gate failure and `--patch` renames it.
- **Casing is now checked.** Object describe is case-insensitive, so a wrong-cased
  ERD key used to read as present. `validate_erd_against_org.py` now reports a key whose
  describe name differs and exits non-zero; the three keys the 264 refresh carried
  wrong (`PriceBook2`, `PriceBookEntry`, `PricingAPIExecution`) were renamed with their
  edges, diagrams and snapshots. Newer Revenue Cloud objects really are `PriceBookRateCard`
  and `PriceBookEntryDerivedPrice` (capital B); the legacy `Pricebook2`/`PricebookEntry` are
  lowercase, so never normalise by pattern.
- **`refersTo` must match an ERD node key exactly.** `query_erd.build_relationship_index`
  tests `ref in erd["objects"]`, which is case-sensitive, so a target that is right in
  API terms but spelled differently from the node key (a `PricebookEntry` target against a node keyed
  `PriceBookEntry`, as the ERD once had) makes traversal stop silently rather than error. The same applies to
  a target carrying a parenthetical like `Invoice (the master object)`.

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
  --orgs rlm-base__264ent,rlm-base__264pde
```

## The Three Orphan Classifications

When the validator finds a field in `erd-data.json` that isn't in the org, classify it:

| Class | Meaning | Action |
|---|---|---|
| **A — RC feature-gated** | Field IS declared in an RC-related schema module (billing, usage) gated by an org setting or API-access check that's not enabled in this org | **KEEP** — document as feature-gated. Field is canonical RC schema. |
| **B — Other-cloud** | Field IS declared but in a non-RC schema module (for example field service fields like `Asset.Availability`) | Decide: keep as cross-cloud documentation, OR remove if ERD is RC-only. |
| **C — PDF artifact** | Field is NOT declared in any platform schema definition (PDF chapter sweep, `*Id` self-reference, related-list column, enum value, typo) | **REMOVE** — pollutes ERD without being real schema |

The standard `safe_only` mode of `cleanup_orphan_erd_fields.py` only removes class C (and only if `description` is empty AND `refersTo` is null). For class A/B and class C with descriptions, manual review against the platform's schema definitions is required.

## Common Pitfalls (verified from prior cleanup work)

### Pitfall 1: Ignoring the chapter-sweep signature
The v260 PDF extraction conflated fields from multiple objects in the same chapter into individual object field lists. Watch for:
- An entity with 20+ orphans where the canonical entity has only 4-10 flexFields → 100% PDF artifacts
- Top offenders historically: `AttrPicklistExcludedValue` (68 orphans, 4 real fields), `TaxPolicy` (61 vs 4), `QuoteLineRateCardEntry` (56 vs 7)

### Pitfall 2: Self-`Id` suffix orphans
A field like `EntityNameId` on `EntityName` is almost always a PDF artifact (related-list column harvested as a field). The actual field uses just the relationship name.

### Pitfall 3: Sibling-entity name pollution
PDF extraction sometimes attaches a sibling entity's fields to the wrong object. Example: `SeqPolicySelectionCondition` field-listed on `SequenceGapReconciliation`.

### Pitfall 4: Definition-vs-runtime split
DRO has paired entities — `FulfillmentStepDependencyDef` (design-time, references `DependsOnStepDefinition`) vs `FulfillmentStepDependency` (runtime, references `DependsOnStep`). Don't conflate.

### Pitfall 5: Polymorphic lookup confusion
Fields like `UsageEntitlementBucket.ProductId` don't exist as direct FKs — products reach those entities only through polymorphic `Parent`/`GrantBindingTarget` lookups.

### Pitfall 6: Casing matters
`Asset.RolledbackAssetAction` (lowercase 'b') is a PDF artifact — canonical is `RolledBackAssetAction` (capital 'B'). Same for `PricingAPIExecution` → canonical `PricingApiExecution`.

### Pitfall 7: Currency-conversion fields are real
The pattern `*CnvAmount` / `*CnvRate` / `*CnvDate` / `*IsoCode` IS canonical RC schema, gated by invoicing or multi-currency being enabled. Always keep these — they appear identically across CreditMemoLineTax and InvoiceLineTax.

## What Was Verified

**264 (2026-11-29).** `scripts/erd/schema_diff/264-schema.json` was re-captured with
`extract_schema.py` from one fresh 264 default build: 256 objects, 3,958 fields, `cascadeDelete`
recorded (false on every field). Reconciled against it, the ERD holds 265 objects, 4,290 fields,
1,111 relationships; the nine ERD objects the capture lacks are gated by an org setting and carry
`gatedBy` [Repo: docs/erds/erd-data.json] [Repo: scripts/erd/schema_diff/264-uncovered-objects.txt].
The count fell from 4,291 because `AssetTag` was reworked: two fields read wrongly from a PDF were removed,
`Type` was added, and `ItemId`, `Name` and `TagDefinitionId` were retyped from the dev guide and the
traced platform behaviour; those rows are not describe-verified.

**264 (2026-08-15).** `erd-data.json` is a 264 capture: 263 objects and 4,252 fields
(674 relationships) at that refresh. Cross-validated across two 264 `ent` scratch orgs, which
agreed field-for-field — 254 describable objects, 3,913 platform fields each. 264 had no
schema definitions or Metadata Coverage Report at this refresh (264 definitions became available
on 2026-11-24; its verification pass is pending), so the
verification below carries forward from 262 rather than being re-run, and a live org is ground
truth for this release. The refresh added 70 fields and 12 relationships, removed the 8 fields
264 retired, and left the previous release's documented orphan set untouched. The delta file,
`scripts/erd/schema_diff/262-vs-264-diff.md`, was regenerated on 2026-11-29 against the later
capture, so its counts differ from this pass's.

Three data-quality classes were also repaired against the org, all pre-existing:
8 relationship rows whose target contradicted the org (including
`ProductUsageResourcePolicy.UsageAggregationPolicyId`, which pointed at
`UsageResource` instead of `UsageResourceBillingPolicy` — the same accumulation
policy that `UsageResourcePolicy.UsageAggregationPolicyId` also binds, at resource
rather than product-and-resource level, so neither is the sole binding site);
94 reference fields with a null `refersTo`;
and 10 `refersTo` values whose casing matched no ERD node, which silently broke
traversal (`PricebookEntry` vs the ERD's then-key `PriceBookEntry`, since renamed).
Later, every reference field gained a relationship row for each of its targets that is
an ERD node (a polymorphic field one per target), and the field types were aligned with the 264 snapshot
(`scripts/erd/schema_diff/264-schema.json`) on reference-ness: fields it types as
references are typed `reference`, and fields it types otherwise lost the `reference` type
and `refersTo` they had carried from the docs. The relationship count above is after both.

**262 (2026-05-27).** 127 entities individually verified against the platform's
schema definitions.
Outcome: 498 PDF artifacts removed, 38 orphans remain (all explicitly-documented
feature-gated or cross-cloud fields). Findings persisted at:

- `.agents/artifacts/topics/orphan-fields/orphan-field-ownership.json` — structured per-entity classification database
- `.agents/artifacts/topics/orphan-fields/orphan-field-ownership.md` — narrative research findings
- The 262 schema audit (private artifacts): the 262 release schema research
- The 262 cross-validation (private artifacts): cross-validation between the platform's schema definitions and org introspection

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
- A field removal is backed by the platform's schema definitions (Workflow B) or a live describe, not by one org's list alone.

## Related

- [`release-data-plan-audit.md`](references/release-data-plan-audit.md) — read at the start of a release, or before calling a data plan audited for it: snapshot, audit, triage
- `revenue-cloud-data-model` skill — the data model itself
- `sfdmu-data-plans` skill — uses ERD to validate plan CSVs against schema
- `scripts/erd/schema_diff/` — schema diff tooling
