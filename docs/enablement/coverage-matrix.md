# Revenue Cloud Enablement — Coverage Matrix

Working document tracking what enablement artifacts exist across releases, what's missing, and what needs to be created or updated.

**Version mapping** (RCA package versions → seasonal release):

| Folder | Package | Release | Status |
|---|---|---|---|
| `248/` *(label only)* | 248 | Spring '24 | Reference only — oldest, sparse |
| (none) | 250 | Summer '24 | Missing entirely |
| `252/` *(label only)* | 252 | Winter '25 | Exercises only (PDF) |
| `254/` *(label only)* | 254 | Spring '25 | Exercises only (PDF) |
| `256/` *(label only)* | 256 | Summer '25 | Exercises only (PDF) |
| `258/` *(label only)* | 258 | Winter '26 | Exercise drafts (some incomplete, PDF) |
| (none) | 260 | Spring '26 | Per-release drafts removed |
| (none) | 262 | Summer '26 | **Prior GA reference** — Help snapshot (935 articles) landed; QB demo script drafted (moved to `264/`); per-area Hands-On extracts pending master sign-off |
| `264/` | 264 | Winter '27 | **Current release cycle** — scaffold only. The 264 Help snapshot (1,875 articles) and feature index are populated from the Help corpus; authoring is blocked on tier verification; the Revenue release notes are captured (PR #480) and cross-referenced into it, with note-backed rows provisionally GA, Invoice Risk Scoring Pilot and three note-less New rows tier-unknown until confirmed at GA (feature freeze 2026-08-14; GA waves 2026-09-05 → 2026-10-10) |

> *Label only* = the **`248/`–`258/`** values appear in carry-forward citations across the catalog as non-clickable identifiers for external PDFs that live outside git (see `docs/enablement/README.md` § *Directory map*). They are **not** directories in this checkout. `264/` exists as a real per-release directory.

Most "Overview" links in the journey map point out to Salesforce Help; we author **Hands-On Exercises only**.

---

## Coverage by Functional Area

Legend: ✅ have it · ⚠️ partial/draft · ❌ missing · — not in journey map for that release

| Functional Area              | 264 (W'27) | 262 (Su'26) | 260 (Sp'26) | 258 (W'26) | 256 (Su'25) | 254 (Sp'25) | 252 (W'25) | 248 (Sp'24) |
|------------------------------|---|---|---|---|---|---|---|---|
| Context Service              | ❌ not started | ⏳ pending | — (removed) | ⚠️ draft (placeholder header) | — | — | — | — |
| Product Catalog Management   | ❌ not started | ⏳ pending (master pilot drafted) | — (removed) | ⚠️ draft | ✅ | ✅ | ✅ | ✅ |
| Salesforce Pricing           | ❌ not started | ⏳ pending (master pilot drafted) | — (removed) | ⚠️ draft | ✅ | ✅ | ✅ | ✅ |
| Configuration / Configurator | ❌ not started | ⏳ pending | — (removed) | ⚠️ draft (filename "Product Configurator") | ✅ | ✅ | ✅ | — |
| Transaction Management       | ❌ not started | ⏳ pending | — (removed) | ⚠️ draft | ✅ | ✅ | ✅ | — |
| Dynamic Revenue Orchestration| ❌ not started | ⏳ pending | — (removed) | ⚠️ draft | ✅ | ✅ | ✅ | — |
| Usage Management             | ❌ not started | ⏳ pending | — (removed) | ⚠️ draft | ✅ | ✅ | ✅ | — |
| Invoice Management           | ❌ not started | ⏳ pending | — (removed) | ⚠️ draft (placeholder header) | ✅ | ✅ | ✅ | — |
| Revenue Cloud Billing        | ❌ not started | ⏳ pending | — (removed) | ❌ | ✅ | ✅ | — | — |
| Advanced Approvals           | ❌ not started | ⏳ pending | — (removed) | ❌ in 258 (journey map shows it) | — (overview-only in Su'25) | ✅ Release Overview only | ✅ | — |
| CLM / Contracts              | — (dropped in W'26 and later) | — (dropped in W'26 and later) | — | — (dropped in W'26) | — | ✅ | ✅ | — |

Every 264 cell is `❌ not started` by design: authoring is gated on tier (GA/Beta/Pilot) verification. The Help-derived 264 feature index is cross-referenced against the captured 264 release notes. No note is labelled Beta or Pilot, so rows backed by a release note are provisionally GA. Invoice Risk Scoring is Pilot (Help titles), and three New rows with no note (Billing Start Month and Next Billing Date Override, Exclude From Billing, Custom Dynamic Addition Screen Flow) have no known tier; every tier still needs confirming on a live org at GA.

### Per-release SE/partner artifacts (non-extract)

In addition to the per-area Hands-On extracts tracked above, `docs/enablement/{version}/` also hosts SE/partner artifacts that are **not** filtered views of master — they have their own authoring SKILL and are released as standalone deliverables.

| File | Release | Status | Source |
|---|---|---|---|
| [`264/qb-demo-script.md`](264/qb-demo-script.md) | 264 | 🚧 Draft (relabeled from the 262 draft, 2026-10-29; walked on 264, 2026-12-27) | Generated 2026-05-24 via [`skills/qb-demo-script/SKILL.md`](../../skills/qb-demo-script/SKILL.md); pending SME pass for the rows not walked, Known-Bugs population, image capture, Slack canvas publish |

### Notes on draft state of 258 PDFs

All 258 files are titled "Enablement Exercises, Version 1.0, Winter '26" — confirmed exercise content (not overview decks) despite the "External" filename suffix.

Several have **placeholder headers** (`Salesforce Feature Name` instead of the actual feature name) — these are drafts that were never finalized:

- Context Service (22pp)
- Invoice Management (23pp)

The rest carry proper headers but should still be reviewed for completeness.

---

## Data Shape Evolution Across Releases

The example data used in exercises has changed across releases. This affects how much can be ported vs. needs rewriting.

| Release | Example company / data | Notes |
|---|---|---|
| 248 (Sp'24) | "Acme" + Android/iOS phones | Generic, pre-RCA naming ("RLM" prefix on filenames) |
| 252 (W'25) | "Laptop Pro Bundle" + various | Different from 248 |
| 254 (Sp'25) | (no clear company tag found in PCM) | Mixed |
| 256 (Su'25) | **"QuantumBit (SmartBytes company)"** | First clear use of QB |
| 258 (W'26) | Generic Setup-driven instructions | Few specific data references |

The current `rlm-base-dev` data plan (`datasets/sfdmu/qb/`) builds the **QuantumBit** catalog — 314 products across 28 PCM objects, with structured attributes, classifications, and bundles. This is the org shape that any new Winter '26 (or later) exercises should align to.

The customer accounts (Infinitech, Global Media and seven more) come from the `scratch_data` plan, which the build loads when `sample_data` is on (the default).

---

## Filename Normalization Recommendation

Current naming is inconsistent:

- `248 RLM Pricing Hands-on Exercises.pdf`
- `Winter '25 - Pricing Exercises.pdf`
- `Spring '25 Pricing Hands On Exercises.pdf`
- `Summer '25 - Salesforce Pricing.pdf`
- `Salesforce Pricing - Winter '26 Revenue Cloud - External.pdf`

Proposed convention going forward:

```
{version} - {area} - Hands-On.pdf      # exercises
{version} - {area} - Overview.pdf      # if/when overview decks are authored
```

Example: `258 - Salesforce Pricing - Hands-On.pdf`

Sorts cleanly by version, area is unambiguous, type suffix lets both kinds coexist.

---

## Open Questions for Author

1. **Scope of org/data change** — Is the work to:
   - (a) migrate exercises that still reference older data shapes (Acme, Laptop Pro) onto the QuantumBit catalog?
   - (b) update QuantumBit-aligned exercises to reflect changes within QB itself (new products, restructured bundles, renamed fields)?
   - (c) both?
2. ~~**Target release** — Is Winter '26 (258) the deliverable…~~ — **Resolved 2026-05-22.** 262 (Summer '26) is the current development cycle; 260 (Spring '26) is the prior GA reference. Master exercises target 262; 260 per-release extracts remain in the catalog as the prior-release authoring output. **(Superseded 2026-09-16 by the 264 cutover: `main` now carries the 264 / Winter '27 preview line; 262 is the prior GA reference on `release/262`. See the version-mapping table above.)**
3. **Advanced Approvals** for 258 — needs to be authored from scratch? The journey map includes it, but no draft exists in the 258 folder. (Lower priority now that 260 has a `.md` draft.)
4. **Recordings** — Winter '26 page in the journey map omits the "Recording" links every prior release had. Intentional (no recordings this cycle), or TODO?

---

*Last updated: 2026-09-16 — synced the active-release rows to the 264 cutover: `main` now carries the 264 / Winter '27 preview (pre-GA) line, and 262 is the prior GA reference on `release/262`. Prior: 2026-08-13 — added the 264 (Winter '27) column and per-release directory with the `264` branch cut.* <!-- release-ref: allow -->
