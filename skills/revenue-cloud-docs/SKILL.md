---
name: revenue-cloud-docs
description: >-
  Verify how a product feature works or is named, against captured Salesforce Help and
  Developer Guide snapshots for Revenue Cloud (Agentforce Revenue Management). Use
  before writing or accepting any passage, exercise, doc or review response that asserts
  product behavior, when checking object names, field labels or terminology for a
  release, or when refreshing the snapshot for a new release with `python -m
  scripts.doc_snapshot`. Snapshots live under `docs/salesforce/{release}/`.
metadata:
  area: knowledge
  title: "Revenue Cloud Docs"
  router: "Ground claims against Salesforce Help"
  version: "1.1.0"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Revenue Cloud Help Snapshot — AI Grounding Source

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use the Salesforce Help portal snapshots at `docs/salesforce/{release}/help/` as the canonical source of truth for product claims about Revenue Cloud — Billing, Pricing, Quoting, Orders, Contracts, Assets, Usage, and the adjacent areas. Every Trailhead module, enablement exercise, internal doc, or SME review response that asserts something about how Revenue Cloud works should ground that assertion against an article in the snapshot before being written or accepted.

For **developer-facing** material — standard object/field reference, Business APIs, Apex, Metadata/Tooling API types, invocable actions, and **Constraint Modeling Language (CML)** — use the companion **Developer Guide snapshot** at `docs/salesforce/{release}/dev-guide/` (the atlas Revenue Management Developer Guide). See [Developer Guide snapshot (site)](#developer-guide-snapshot-site) below. Rule of thumb: **Help = how an admin/seller uses a feature; Dev Guide = the objects, fields, APIs, and CML a developer builds against.**

**Which releases and areas are captured.** Run `python -m scripts.doc_snapshot list` to see every preset, and open the corpus's `index.md` for what has actually been captured. On the active release, a Help preset without a floor (`min N` in `list`) hasn't been verified yet, so don't treat its text as current-release content. Pre-GA, an area can keep serving the previous release's text after the new release's pages appear.

**Retention.** The repo keeps the current and previous release's corpora in-tree (today 264 and 262). When a new release is captured, remove the oldest corpus in the same change and repair its referrers.

**Why a snapshot.** The Help portal renders in the browser, so `WebFetch` and `curl` get back an empty page shell.

## Quick Rules

1. **Ground product claims before writing them.** If you're about to assert that a Revenue Cloud feature does X, grep the snapshot for X first. If no matching article appears, look for the area root (`ind.{area}.htm`) and walk its child article list.
2. **Article IDs are the stable identifier.** Filenames map 1:1 to Salesforce Help portal article IDs. The URL `https://help.salesforce.com/s/articleView?id=ind.billing.htm&type=5` corresponds to `docs/salesforce/{release}/help/articles/ind.billing.htm.md`.
3. **Use frontmatter, not body text, for filtering.** `release`, `area`, `parent_article`, and `fetched_at` are machine-readable. Body text is the substantive content, up to the source-attribution note the tool appends to every file it captures (after a `---` rule). That note is boilerplate, not article content: don't quote or ground claims on it, and expect it to match broad greps.
4. **Re-snapshot when a release ships.** Run `python -m scripts.doc_snapshot help --release {release} --area {area}`. Re-running is safe: it fetches only articles not yet captured, unless you pass `--mode refresh`.
5. **Manifest is the index.** `docs/salesforce/{release}/help/manifest.json` lists every discovered article with status (captured / pending / errored). Use it for tooling; use `index.md` for human reading.
6. **Don't paraphrase from memory.** If you remember how a Revenue Cloud feature works, that memory might be stale or wrong — Salesforce renames objects, deprecates features, and refactors article structure between releases. Read the article, then write.

## DO NOT

1. **DO NOT** rely on the PDF compendiums (`docs/salesforce/{release}/revenue-cloud-*.pdf` or `salesforce-release-notes-*.pdf`) — they're gitignored and may not exist locally. The snapshot replaces them.
2. **DO NOT** hand-edit captured article markdown. The capture overwrites all `.md` files in `articles/` on refresh. If an article is wrong or stale, refresh from source. If you need to annotate an article with internal commentary, do it in a sibling note file (e.g., `articles/ind.billing.htm.notes.md`), not in the captured file. **Narrow exception:** a verified glued-link/duplicated-label artifact (see Known limitations below) is a hand-edit, not a refresh, because refreshing re-fetches the identical upstream typo — refreshing does not fix it and would silently undo the hand-edit on the next run. When you make this exception, update the manifest's `body_length` for that article and the affected area's + grand `total_captured_body_chars` to match (`docs/salesforce/{release}/help/manifest.json`), so the stats stay consistent with the file on disk.
3. **DO NOT** assume an article ID survives a release. `ind.billing_milestone.htm` (260) became `ind.billing_milestone_plans.htm` (262). Always grep titles AND check the current release's manifest before linking.
4. **DO NOT** confuse SObject field names with Help-portal labels. `ShouldCaptureTaxesAtHeader` is the field name; **"Capture Taxes at Header"** is the user-facing label. Both refer to the same feature. When writing seller-facing content, prefer the label; when writing developer content, prefer the field name; cite both when in doubt.
5. **DO NOT** trust thin (under ~300 bytes) Data Model articles for object schemas. Those articles are typically image-based ERDs; the `innerText` capture only retrieves the headline sentence. For object schemas, use the `revenue-cloud-data-model` skill instead.

## Sources and locations

| Path | Purpose |
|---|---|
| `docs/salesforce/{release}/help/articles/{article_id}.md` | One captured Help article, markdown body + YAML frontmatter |
| `docs/salesforce/{release}/help/manifest.json` | Machine-readable index: status, body length, parent, release, file path |
| `docs/salesforce/{release}/help/index.md` | Human-readable index: stats, captured table, pending/errored sections |
| `docs/salesforce/{release}/release-notes/` | The Revenue section of that release's release notes (`release-notes.rn_*`), same layout as `help/`, for releases with a `release_notes` preset. Use for "what changed in this release" and enablement Where/Who/How lines. Beta/Pilot tiers come from Help article titles, not from release notes. |
| `scripts/doc_snapshot/` | The snapshot tool that produces all of the above ([README](../../scripts/doc_snapshot/README.md)). |
| `scripts/doc_snapshot/presets.yaml` | Every Help area and developer guide captured, per release. `python -m scripts.doc_snapshot list` prints them. |

Every captured page carries YAML frontmatter; a Help sample and the developer-guide fields are in [`areas-and-corpora.md`](references/areas-and-corpora.md).

## Developer Guide snapshot (site)

The **Revenue Management Developer Guide** lives in a different documentation system from Help. It moved from the "atlas" viewer to a server-rendered site, `developer.salesforce.com/docs/revenue/revenue-management/guide/`. The snapshot tool's `dev-guide` subcommand (preset `rlm`, `source: site`) captures it into `docs/salesforce/{release}/dev-guide/`, using the same layout as Help.

| Path | Purpose |
|---|---|
| `docs/salesforce/{release}/dev-guide/articles/{page_id}.md` | One captured guide page, markdown body + YAML frontmatter. `page_id` is the site slug (`rlm-get-started`); a 262 or older corpus still uses atlas ids (`rlm_get_started.htm`) |
| `docs/salesforce/{release}/dev-guide/manifest.json` | Machine index: page status, section, parent, `doc_version` (atlas) or `api_version` (site), file path |
| `docs/salesforce/{release}/dev-guide/index.md` | Human index: stats + pages grouped by TOC section |

### Industries Common Resources Developer Guide (`dev-guide-industries`)

Revenue Cloud builds on shared **Industries platform services** that its own dev guide doesn't document: Business Rules Engine (expression sets, decision tables and matrices), Context Service, OmniStudio, Discovery Framework (guided selling), Data Processing Engine/Batch, Decision Explainer, Collections and Recovery, Action Launcher, and Timeline. Ground those claims in `docs/salesforce/{release}/dev-guide-industries/` (same layout, chosen sections only). At 264, articles are named by slug, but 24 pages keep their atlas text under their atlas `.htm` id: cite that id, not the slug (so do the two held 264 revenue-guide pages). Read [`areas-and-corpora.md`](references/areas-and-corpora.md) before you cite a Metadata API type or a page whose slug has no file: it says which. Contracts (CLM): `dev-guide-contracts/`. Old atlas ids: `legacy_id_map`, else `unmapped_legacy_ids`, in the guide's manifest.

At 264, two Help areas sit beside the Revenue areas: **`docgen`** (`ind.sf_docgen_*`: Context Service mapping, filters, transformations, plug-ins) and **`dpe`** (`ind.dpe_*`, Data Processing Engine); more: `areas-and-corpora.md`.

**When to use which.** Ground **developer** claims (object/field API names, Business APIs, Apex, Metadata/Tooling types, invocable actions, **CML syntax and semantics**) against the dev-guide snapshot; ground **admin/seller** claims (feature setup, how-to, configuration) against the help snapshot. The CML section (`section: Constraint Modeling Language`, `cml-*.md`) is the canonical reference for constraint-model authoring and the QuantumBit constraint-model work.

### ⚠ Where neither snapshot is authoritative: usage/consumption runtime semantics

Usage Management is the known gap in both corpora. Splitting a claim by developer
vs admin does **not** work here — check what each source actually gives you:

| Claim type | Where it lives | Example |
|-----------|----------------|---------|
| Object/field shape, picklist values | Dev guide (reference only) | `sforce-api-objects-usagecommitmentpolicy.md` names `CommitmentRate` and its two values |
| What a configuration value *means* | Help (one-line definitions) | `ind.um_create_usage_commitment_policy.htm.md` defines `Bounded Object Rate` / `Lowest Commitment Rate` |
| **Runtime behaviour** — drawdown order, what each bucket decrements by, why a rated summary is empty | **Neither.** Establish by live verification. | commitment drains before grant; commitment by *discounted* qty, grant by *raw* |

**Do not infer runtime behaviour from a field description in either snapshot** — the
descriptions are one-line and omit ordering and interaction entirely. When you
establish such a rule live, record it in
`skills/revenue-cloud-data-model/references/domains/usage.md` (rules) and
`docs/guides/qb-consumption-demo-scenarios.md` (worked arithmetic) so the next agent
does not have to rediscover it.

## Common grounding workflows

### Finding the article that covers a topic

```bash
# By literal term in body
grep -rl "Billing Arrangement" docs/salesforce/264/help/articles/

# By article title in manifest
python3 -c "
import json
m = json.load(open('docs/salesforce/264/help/manifest.json'))
for a in m['articles']:
    if 'arrangement' in a['title'].lower():
        print(a['article_id'], '-', a['title'])
"

# By article ID prefix (all milestone-related)
ls docs/salesforce/264/help/articles/ind.billing_milestone*.htm.md
```

### Reading an article cleanly (skip frontmatter)

```bash
# Skip frontmatter, print body only
awk '/^---$/{c++; next} c==2{print}' \
  docs/salesforce/264/help/articles/ind.billing_invoice_batch_run.htm.md
```

### Checking a Trailhead claim

Read the matching article in full, confirm the wording or note the discrepancy, and cite the article ID from the frontmatter, not a guess at the URL ([`areas-and-corpora.md`](references/areas-and-corpora.md)).

## Refresh workflow

Use the standalone tool, `python -m scripts.doc_snapshot`; it needs no org and no CumulusCI. Install steps, options, and add-an-area and add-a-release recipes are in [`scripts/doc_snapshot/README.md`](../../scripts/doc_snapshot/README.md). Read [`refresh-and-capture.md`](references/refresh-and-capture.md) before you capture or refresh anything: release steps, capture guard, referrer sweep, developer-guide refresh commands, 264 site-guide state, and the `diff -u` that compares releases. Its rules:

- **Refused pages.** A refresh refuses a not-found page or a truncated stub and keeps the prior file. Treat a refused page as a lead, not a failure to silence: read the live page before overriding with `--accept-shrinkage ID[,ID...]`.
- **Before capturing an area,** compare a few of its articles with the previous release's corpus. If no article IDs are new and the shared articles' text is unchanged, the area is probably still serving the previous release, so wait.
- **Capture a release's site guides before the next GA moves the site.** It serves only the current release; after it moves, older text exists only as PDFs.
- **Don't delete held atlas pages.** At 264 some pages keep the atlas capture, the only copy, because the site dropped or never had their content. The two held revenue pages stay until the site restores the content; then rerun with `--mode refresh`.
- Commit the corpus and `presets.yaml` together.

## Per-area snapshots

Each functional area has its own root Help article and ID prefix. They follow the data-model domains, but **not one-to-one**: for example, Quote, Order, Contract, Asset and Lifecycle articles are ONE area. Always verify a prefix with the live sidebar before assuming.

| Area | ID prefix | Area | ID prefix |
|---|---|---|---|
| PCM | `ind.product_catalog` | DRO / Fulfillment | `ind.dro` |
| Pricing | `ind.pricing` | Usage Management | `ind.um` |
| Rate Management | `ind.rm` | Billing | `ind.billing` |
| Configurator | `ind.product_configurator` | Advanced Approvals | `ind.approvals` |
| Transaction Management | `ind.qocal` | Agentforce for Revenue Cloud | `ind.rev_agent` |
| Collections and Recovery | `ind.collections` | | |

Read [`areas-and-corpora.md`](references/areas-and-corpora.md) for each area's root article ID, the agent article map and the manifest's per-area fields.

- **Don't conflate adjacent domains.** Usage Management and Rate Management are two distinct areas, and so are Pricing and Rate Management. Configurator is its own area. Content that spans two needs both snapshots.
- **Two different "collections" topics.** Collections and Recovery (`ind.collections*`) lists Financial Services Cloud and Automotive Cloud, not Revenue Cloud, on its editions page, so confirm licensing before promising it on a Revenue Cloud org. Billing's own collections workflow is `ind.billing_collections*`. Grep both prefixes for a collections claim.

### Agent content is cross-cutting — grep across multiple snapshots

The subagents under **Agentforce for Revenue Cloud** have their topic reference under `ind.rev_agent_*`, but their how-to articles live under each area's prefix. When grounding an agent claim, **grep across ALL captured snapshots**:

```bash
# Catches both topic-reference and how-to articles
grep -l "Quote Management" docs/salesforce/264/help/articles/*.md
```

## Known limitations

Read [`known-limitations.md`](references/known-limitations.md) when an article is thin, an ID returns a 404, a field name finds nothing or text looks glued, and before any hand-edit.

- **Data Model articles are thin** and **image-only content is invisible**: use the `revenue-cloud-data-model` skill for object schemas.
- **Article ID renames are silent.** On a 404, search the new release's manifest by title.
- **SObject field names and Help labels diverge.** Search by both the field name AND the human label.
- **Some articles span multiple Help tabs**, and only the main tab is captured. If one seems incomplete, open it in a browser.
- **Glued links and duplicated labels are upstream typos.** Verify the hit against the live DOM first, then hand-edit, only in the active release's corpus (DO NOT 2).
- **`X, formerly X` in release-note `Where:` lines is upstream text**; do not hand-edit it.

## Validation Checks

This skill reads and refreshes repository files only; it writes nothing to an org.

- `python -m scripts.doc_snapshot check --active` exits 0 on the active release: every article has its
  source-attribution footer, no unreadable file, no BOM, no unclosed frontmatter. Glued-link
  hits are a spot-check, not a failure.
- After a capture, `python -m scripts.doc_snapshot check --release <release>` and the snapshot tests
  (`python -m pytest -q tests/test_snapshot_guard.py tests/test_snapshot_help.py tests/test_snapshot_site_guide.py`)
  pass; install `scripts/doc_snapshot/requirements.txt` first.
- A claim cites an article path under `docs/salesforce/<release>/` for the release it describes
  and says so when the article is thin or the corpus is a different release.
- Do not hand-edit a captured article except the upstream-typo case in **DO NOT**.

## Cross-reference with related skills

- **[`salesforce-contracts`](../salesforce-contracts/SKILL.md)** — dedicated setup, query, clause, template, and lifecycle workflows for Salesforce Contracts CLM. Use this alongside the snapshots when a task needs configuration or org-data guidance.
- **[`release-enablement`](../release-enablement/SKILL.md)** — for authoring Hands-On exercises per release. The snapshot is a primary input to that workflow.
- **[`revenue-cloud-data-model`](../revenue-cloud-data-model/SKILL.md)** — for object/field reference, ERDs, and schema details. Use this when the Help docs are thin (Data Model articles, image-only content).
- **[`doc-consistency`](../doc-consistency/SKILL.md)** — pre-merge consistency checks. When the snapshot reveals product renames or terminology shifts, propagate them through internal docs that reference the Help articles.
- **[`sfdmu-data-plans`](../sfdmu-data-plans/SKILL.md)** — for QuantumBit sample data referenced in walkthroughs.

Read [`change-log.md`](references/change-log.md) when a citation names an old tool path or CumulusCI task.
