# Revenue Cloud Entity Relationship Diagrams

This directory contains the canonical Revenue Cloud ERD dataset and its domain diagrams. The interactive viewer combines that baseline with a separately sourced Contracts CLM extension.

**Current baseline:** Release 264 (Winter '27, API v68.0) — **265 objects, 4,290 platform fields, 1,111 relationships** across 9 domains.

The release/apiVersion values here and in `erd-data.json` are *provenance*: they
record which orgs the schema was extracted from, not a version the file is pinned
to. Bumping them without re-extracting would make the ERD claim to describe a
release while serving another one's data.

The core `erd-data.json` reflects **canonical Revenue Cloud platform schema only** — custom fields (any `__c` suffix, including project `RLM_*__c` and managed packages) are excluded by validation tooling. The committed 264 snapshot (`scripts/erd/schema_diff/264-schema.json`) is one capture of a fresh 264 default build read on 2026-11-29 (256 objects / 3,958 fields), and the field metadata is reconciled against it. The earlier 2026-08-15 capture was cross-validated across two independently built `prepare_rlm_org` 264 orgs (`<merged-org-alias>` and `<fresh-org-alias>`, both `ent` shape), which agreed field-for-field (254 describable objects and 3,913 platform fields each); it has since been replaced. The 127-entity platform schema verification was done on 262 and carried forward; it was not re-run for 264, which had no platform schema definition pass or Metadata Coverage Report at the 2026-08 refresh, so a live org remains ground truth for this release.

**262 → 264:** 83 fields added, 14 removed, 0 type changes, 3 relationship changes,
317 picklist values added and 12 removed, across 67 changed objects. The diff also
lists `OrderItemRecipient` and `QuoteLineItemRecipient` as added objects, but both
existed in 262: the 262 capture's object list left them out, so that is a difference
between the two lists, not a 264 change. Six of the 14 removals are tax
fields a tax-off build does not describe (`Quote` and `QuoteLineItem` `TotalTaxAmount`
and `TotalPriceWithTax`, `QuoteLineItem.TaxTreatmentId`,
`TaxEngine.ShouldCaptureTaxesAtHeader`), not retirements. The other 8 are usage-domain,
and **7 of them** are a single
architectural move rather than attrition: 264 relocated the usage policy bindings
off the definition and runtime objects and onto `ProductUsageResourcePolicy`, the
**product-and-resource-specific** binding site. `UsageResourcePolicy` still carries
the same four policy lookups at **resource** level in a 264 org, so PURP is the new
binding site, not the only one.

The 8th removal, `TransactionUsageEntitlement.DrawdownOrder`, is **not** part of that
move — PURP has no drawdown field. In 264 drawdown ordering lives on
`ProductUsageGrant` and on the per-transaction policy objects. Full delta, including
the SFDMU `--impact` cross-reference, at
`scripts/erd/schema_diff/262-vs-264-diff.md`.

<details>
<summary>260 → 262 (previous baseline, kept for history)</summary>

Per-object 262 schema changes. The 260 → 262 delta is **field-level additive** (45 fields added, 0 removed, 0 type changes, 2 polymorphic-reference targets expanded — e.g. `Invoice.ReferenceEntityId` now also accepts `Opportunity`/`Quote`) with **value-level picklist deltas** of 243 added and 62 removed. The picklist removals are IANA TimeZone renames (e.g. `America/Catamarca` → `America/Argentina/Catamarca`, `Europe/Kiev` → `Europe/Kyiv`) and cleanup of unused industry-specific `UsageType` values (`InsuranceRuleAction`, `StageManagement`) on fulfillment objects; the picklist-removal audit tabulated the full breakdown. Each removed value was cross-referenced against every CSV under `datasets/sfdmu/{qb,q3,mfg}/**` — **zero maintained-plan rows reference any removed value**. Nine objects with deltas appear in existing SFDMU plans per `scripts/erd/schema_diff/260-vs-262-diff.md`, but **no SFDMU remediation is required**: additive fields can't break loads, and the removed picklist values aren't in use.

</details>

To refresh the ERD against a new release or different org configuration, see `skills/schema-validation/SKILL.md`.

## Generated Files

### Individual Domain Mermaid Diagrams

Detailed core Revenue Cloud ERDs for each domain, suitable for documentation and analysis. Contracts CLM is currently represented in the interactive viewer and its machine-readable extension. The count is
**entities drawn in that file**, which is *not* its domain's object count: a diagram may
draw fewer than its domain holds, all of them, or one more where an edge reaches into
another domain. Do not read one number off the other. For a domain's
object count see the Domain Overview table in
`skills/revenue-cloud-data-model/SKILL.md`. Both are gated by
`tests/erd/test_erd_doc_counts.py`; the numbers below are counted from the files.

- **pcm.mermaid** — Product Catalog Management (33 entities)
  - Product hierarchy, attributes, classifications, and qualifications

- **pricing.mermaid** — Salesforce Pricing (27 entities)
  - Price books, price book entries, and adjustment logic

- **rate-management.mermaid** — Rate Management (11 entities)
  - Rate cards, rate card entries, and rate lookup data

- **configurator.mermaid** — Product Configurator (4 entities)
  - Product configuration flows, rules, and assignments

- **transaction-management.mermaid** — Transaction Management (60 entities)
  - Assets, asset state periods, orders, order items, quotes, approvals
  - Contract items, pricing details, and related transaction records

- **dro.mermaid** — Dynamic Revenue Orchestrator (32 entities)
  - DRO transactions, message sets, outbound messages, and orchestration rules

- **usage-management.mermaid** — Usage Management (23 entities)
  - Product usage grants, usage resources, usage records, and policies

- **billing.mermaid** — Billing (72 entities)
  - Billing accounts, schedules, treatments, invoices, credit/debit memos
  - Payment schedules, tax treatment, and general ledger integration

- **approvals.mermaid** — Approvals (3 entities)
  - `ApprovalSubmission`, `EmailTemplate`, `ApprovalAlertContentDef`

### Master Diagram

- **master.mermaid** — High-level cross-domain relationships
  - Shows key objects from each domain as nodes
  - Illustrates critical cross-domain relationships (e.g., OrderItem → Product2, Invoice → BillingSchedule → Order)
  - Suitable for architecture documentation and executive summaries

### Interactive HTML Viewer

- **revenue-cloud-erd.html** — Force-directed graph with full field detail
  - Combines the core Revenue Cloud baseline (265 objects) with the Contracts CLM extension (40 new objects). The integrated viewer displays 305 nodes, 4,736 fields, and 1,164 relationship edges across 10 domains.
  - **Features:**
    - Click any object node to see all fields (type, description, refersTo links)
    - Fields grouped into Relationship Fields, Data Fields, and Related Objects sections
    - Collapsible field sections with clickable refersTo navigation
    - Domain filtering via colored toggle pills
    - Object search (filters sidebar list and graph simultaneously)
    - Zoom/pan, drag nodes, fit-to-view, label/link toggles
    - Hover tooltips with domain, field count, and click prompt
    - Node size proportional to field count (sqrt scale)
    - Domain color coding with legend
  - Revenue Cloud data is sourced from dual-org 264 cross-validation and the committed 262 snapshot; CLM data is separately cross-checked across four API v68.0 prepared orgs
  - Self-contained (D3.js v7 CDN only external dependency)

- **contracts-erd-data.json** — Separate Contracts CLM viewer extension (40 new objects, 446 fields, 55 relationship edges, 2 of which the baseline already has)
  - Kept separate from the Revenue Cloud baseline so its release-diff history remains comparable
  - Includes Salesforce Contracts guide objects plus related contract status, state-model, and Context Service objects
  - `scripts/erd/schema_diff/264-clm-schema.json` records the four-org describe consensus (48 objects, 553 fields) and feature-gated visibility
  - `scripts/erd/schema_diff/clm-object-list.txt` preserves the explicit selection for future release-aligned extracts
  - Four Developer Guide object pages were absent from the primary org's object inventory and failed direct describe in all four prepared orgs; two included generation status-event objects are marked not SOQL-queryable

- **erd-data.json** — Complete machine-readable schema (265 objects, 4,290 fields, 1,111 relationships)
  - Custom fields excluded by design (project-deployed `RLM_*__c` and managed-package fields)
  - Fields include type, description, and refersTo metadata
  - Regenerate via `scripts/erd/validate_erd_against_org.py --org <alias> --patch` after schema changes (offline against the committed describe snapshot: `--snapshot scripts/erd/schema_diff/264-schema.json --patch`)
  - Field metadata is validated by `data/*.json` against the JSON Schemas in `schema/`; `python tests/erd/test_erd_field_gate.py` fails when any field disagrees with the snapshot

The viewer build merges `erd-data.json` with `contracts-erd-data.json`; the base
Revenue Cloud statistics below intentionally describe only the first dataset.

## How to Use

### Viewing Mermaid Diagrams

Mermaid files can be viewed in several ways:

1. **GitHub** — Automatically renders `.mermaid` files in browser
2. **Mermaid Live Editor** — https://mermaid.live/
   - Copy-paste diagram content from `.mermaid` files
3. **VS Code** — Install "Markdown Preview Mermaid Support" extension
4. **Local Preview** — Use any Markdown preview that supports Mermaid

### Using the Interactive HTML Viewer

1. Open `revenue-cloud-erd.html` in any modern web browser
2. No installation or build required
3. Use the sidebar to:
   - Filter domains (checkboxes)
   - Search for objects (text input)
   - View statistics
4. Interact with the graph:
   - Hover over nodes to see details
   - Click and drag to pan
   - Scroll to zoom in/out
   - Drag nodes to reposition

## Understanding Relationship Types

### Mermaid Notation

- `}o--||` — Many-to-one (child → parent, typically a Lookup field)
- `||--o{` — One-to-many (parent → child, Master-Detail)
- `||--||` — One-to-one

### Salesforce Relationship Types

- **Lookup** — Optional relationship; child can exist without parent
- **Master-Detail** — Required relationship; child cannot exist without parent
- **Polymorphic** — Field can reference multiple object types (e.g., OwnerId)

## Revenue Cloud Baseline Statistics

- **Total Objects:** 265
- **Total Fields:** 4,290 (canonical platform fields only; custom fields excluded)
- **Total Relationships:** 1,111 (unique cross-object lookups)
- **Total Domains:** 9 (PCM, Pricing, Rates, Configurator, Transactions, Approvals, DRO, Usage, Billing)
- **Last verified:** 2026-11-29 (live reconcile of field metadata on a fresh 264 build; see [validation-report.md](validation-report.md)). Earlier: 2026-08-15 (two 264 orgs cross-validated; 127-entity platform schema check carried forward from the 262 pass)

## Diagram Layout Strategy

### Domain Diagrams
- Draw a domain's objects and their internal relationships — not necessarily every
  object the domain holds, and occasionally one from another domain where an edge
  needs it, which is why the entity counts above are not domain object counts
- Include key field names for context
- Suitable for:
  - Feature documentation
  - Developer onboarding
  - Data model reviews
  - Feature-specific architecture discussions

### Master Diagram
- High-level view showing only key objects per domain
- Shows critical cross-domain relationships
- Suitable for:
  - Executive presentations
  - System architecture documentation
  - Data flow overview
  - Integration planning

### Interactive Viewer
- Full-featured force-directed graph with all objects
- Suitable for:
  - Live exploration and discovery
  - Complex relationship analysis
  - Impact analysis (understanding connected objects)
  - Training and demos

## Maintenance

The current ERD was built by combining the original v260 Developer Guide PDF extraction with org-introspection cross-validation against fresh `prepare_rlm_org`-built scratch orgs (260, 262, then **264**), then individually verifying 127 entities against the canonical platform schema definitions. The Mermaid domain files are **generated** from `erd-data.json` by `scripts/erd/build_mermaid.py` (every object of the domain plus every relationship whose two ends are both drawn; the master file draws a fixed list of core objects) and are checked for staleness by `tests/erd/test_erd_field_gate.py`. Do not edit them by hand.

To refresh after a schema change or new release:

1. Build a fresh scratch org from the target release branch. For a new release, also set `release`, `releaseLabel`, `apiVersion` and `lastRefreshedOn` in the `metadata` of `erd-data.json` now: the first write then stamps every shard with them (full order: `skills/schema-validation/references/release-refresh.md`)
2. Run `python scripts/erd/validate_erd_against_org.py --org <alias> --patch` to add new fields and relationships **and** to correct `type`, the adjudicable `properties` flags (Create, Update, Nillable), `refersTo`, `relationshipName` and `relationshipType` on fields the ERD already carries (shared logic in `scripts/erd/erd_reconcile.py`). `description` is documentation prose that no describe field settles, so it is still re-checked by hand. The same repair runs offline with `--snapshot <snapshot.json> --patch` (no org); objects the snapshot does not cover are listed by `--uncovered-file` (`scripts/erd/schema_diff/264-uncovered-objects.txt`) and keep their prior metadata. `cascadeDelete: true` makes a field Master-Detail, but `false` on a required reference is not evidence of a lookup (a fresh 264 default build reported it false on every field, master-detail-like ones included), so such a field keeps its ERD value; see `skills/schema-validation/SKILL.md`
3. Run `python scripts/erd/cleanup_orphan_erd_fields.py --orgs <alias>,<alias2> --dry-run` to identify candidates for cleanup. Pass **two distinct orgs on the target release with complementary shapes**. Orphans are unioned across orgs, so a second org can only rescue a feature-gated field from deletion — which makes a differently shaped org useful and an identically shaped one inert. Either way, absence from every org is a candidate filter, not proof of removal: confirm each against the platform's schema definitions, or as a retirement by the test in `skills/schema-validation/references/release-refresh.md`, before removing. The release diff alone is not enough: it also lists fields whose feature the target build had off. The 2026-08-15 264 pass used two Enterprise orgs and so removed only 8 fields the diff listed, since confirmed as retired
4. Run `python scripts/erd/erd_shards.py split` and `python scripts/erd/erd_shards.py check` (it names a shard whose stamp has another release or API version than `metadata`), `python scripts/ai/sync_skill_copies.py` (the data-model skill carries a copy), then `python scripts/erd/build_erds.py` to regenerate the HTML viewer and the Mermaid files (`--verify` fails on a malformed viewer payload; `build_mermaid.py --check` fails on stale diagrams), then `python tests/erd/test_erd_field_gate.py`
5. Run `python tests/erd/test_erd_doc_counts.py` and fix whatever it names. Updating the headline triple is not enough: the **per-domain** counts in `skills/revenue-cloud-data-model/SKILL.md` and its `references/domains/*.md` are separate hand-maintained numbers that this repo had never swept, and 8 of that table's 9 rows disagreed with `erd-data.json`, summing to 185 against an actual 263 — under a correct "263 objects" headline. A refresh is when to run it, but not what breaks it: the per-domain counts in `erd-data.json` are byte-identical at `release/262`, so those 15 numbers were wrong before the refresh and would have stayed wrong after it. It also gates the `- **Total Objects:** …` bullets below, which the headline sweep does not read. If you *add* a citation the check will fail on its pinned check count — raise `EXPECTED_CHECKS` deliberately rather than reflexively
6. Re-validate: `python scripts/erd/validate_erd_against_org.py --org <alias> --report /tmp/erd-validation.md` (the committed report opens with a hand-written block that a direct write would erase; to commit a new report, copy it over `docs/erds/validation-report.md` and write the *What this reflects* block again for the new run) and confirm only the **expected feature-gated gaps** remain (diff against the committed `validation-report.md`; the current expected baseline is 9 feature-gated objects unfindable in a default RLM scratch profile — `AssetDowntimePeriod`, `AssetOwnerSharingRule`, `AssetShare`, `AssetTag`, `AssetWarranty`, `PricingProcedureResolution`, `ProductPriceHistoryLog`, `ProductPriceRange`, `ProductSellingModelDataTranslation` — plus **0** objects with field gaps and **50** ERD-side fields that don't surface in a stock org, the feature-gated, cross-cloud and tax-gated set kept on purpose; an offline `--snapshot scripts/erd/schema_diff/264-schema.json` run reads **44**, because the snapshot does not record `LastViewedDate` or `LastReferencedDate` and the validator skips those two names against it, so six such fields on four objects show only in a live run). A clean refresh produces **zero NEW gaps** vs the committed baseline, not zero gaps absolute. An object whose ERD entry names its gate in `gatedBy` (all nine above, each with its gate and evidence in `note`) is listed under *Objects Absent as Expected* instead of *Not Found*. An object listed under *Could Not Be Described* is not a gap; it is a failed run. The script exits 1, and `--patch` writes nothing, until a rerun describes it. A run whose `Account` canary describe reads not found, or whose login is expired or unknown, aborts before the scan with exit 1 (the validator, the orphan cleanup and the schema extractor all check), and a login that expires mid-scan stops further `sf` calls against that org once describes already in flight finish (the remaining objects are listed under *Could Not Be Described*; `--patch` writes nothing, but the `--report` file is still written, so do not diff that partial report); the orphan cleanup also refuses when an org reads every object as not found.

> The 262 baseline was 33 objects with field gaps and 822 ERD-side fields; at 264 the reconciled ERD reads 0 and 50 against a live build, 44 against the committed snapshot (the committed report is the live run made before `--patch`, so it reads 3 and 61, with 8 objects Not Found and 1 Absent as Expected where the reconciled ERD reads 0 and 9; its header says what was applied). The two moved for different reasons, and only one of them is `--patch`: patching adds fields and corrects existing ones but never deletes a field, so it can close org-side gaps (33 → 0) but can never lower the ERD-side count. That fell through deliberate removal — the orphan-cleanup batches, plus the 8 fields retired at the 2026-08-15 refresh and the 11 stubs removed on 2026-11-29 — which is why step 3 exists and why `--patch` is not a substitute for it. Quote the report rather than these numbers if they disagree; `validation-report.md` is generated, this line is not.

`erd-data.json` is composed from the per-domain shards in `docs/erds/data/` (each with a
provenance stamp that names the release it was last verified against, changed or not; see
`scripts/erd/erd_shards.py`). The scripts above write both together;
`python scripts/erd/erd_shards.py check` verifies them. New objects enter with
`validate_erd_against_org.py --add-objects ... --add-domain ...`, not by hand.

Cost of keeping both forms: `docs/erds/` carries about 1 MB more (the shards, 1.0 MB, duplicate
`erd-data.json`, 1.0 MB). Both stay because `query_erd.py`, `build_erds.py`, the tests and the HTML
viewer's fetch read the single composed file unchanged, while review diffs are per domain and each
shard carries its own provenance stamp.

The `revenue-cloud-data-model` skill carries generated copies of `erd-data.json` and `contracts-erd-data.json`, so that its
lookup works without a clone. After either file changes, run `python scripts/ai/sync_skill_copies.py` and commit the copies
with it; the `skill_copies` gate check fails on a stale one.

Detailed workflow at `skills/schema-validation/SKILL.md`.

---

**Last refresh:** 2026-11-29 (Release 264 / Winter '27 / API v68.0); earlier 2026-08-15
**Verified against:** one fresh 264 default build (2026-11-29, the committed `264-schema.json`); two earlier orgs (`<merged-org-alias>` and `<fresh-org-alias>`, both 264, `ent` shape, agreed field-for-field, 2026-08-15); baseline `scripts/erd/schema_diff/262-schema.json`; platform schema check carried forward from the 262 pass
**Custom fields:** Excluded by design (canonical platform schema only)
