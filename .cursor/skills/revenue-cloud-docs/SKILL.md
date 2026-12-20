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
  version: "1.0.0"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Revenue Cloud Help Snapshot — AI Grounding Source

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use the Salesforce Help portal snapshots at `docs/salesforce/{release}/help/` as the canonical source of truth for product claims about Revenue Cloud — Billing, Pricing, Quoting, Orders, Contracts, Assets, Usage, and the adjacent areas. Every Trailhead module, enablement exercise, internal doc, or SME review response that asserts something about how Revenue Cloud works should ground that assertion against an article in the snapshot before being written or accepted.

For **developer-facing** material — standard object/field reference, Business APIs, Apex, Metadata/Tooling API types, invocable actions, and **Constraint Modeling Language (CML)** — use the companion **Developer Guide snapshot** at `docs/salesforce/{release}/dev-guide/` (the atlas Revenue Management Developer Guide). See [Developer Guide snapshot (site)](#developer-guide-snapshot-site) below. Rule of thumb: **Help = how an admin/seller uses a feature; Dev Guide = the objects, fields, APIs, and CML a developer builds against.**

**Which releases and areas are captured.** Run `python -m scripts.doc_snapshot list` to see every preset, and open the corpus's `index.md` for what has actually been captured. On the active release, a Help preset with a floor (`min N` in `list`) has been verified and captured; one without a floor hasn't been verified yet, so don't treat its text as current-release content. Pre-GA, Salesforce publishes Help one area at a time, and an area can keep serving the previous release's text after the new release's pages appear.

**Retention.** The repo keeps the current and previous release's corpora in-tree (today 264 and 262). Older corpora are removed. Help and dev-guide snapshots can be recaptured with `python -m scripts.doc_snapshot` where a preset exists. Hand-curated files (feature indexes, pre-tool release notes) stay in git history. When a new release is captured, remove the oldest corpus in the same change and repair its referrers (`rg -n --hidden -g '!.git' 'salesforce/<release>'`, which also catches relative links).

**To refresh or extend a corpus**, use the standalone snapshot tool, `python -m scripts.doc_snapshot`. It needs no org and no CumulusCI. Install steps, modes, options, how to read a discovery result, and the add-an-area and add-a-release recipes are in [`scripts/doc_snapshot/README.md`](../../../scripts/doc_snapshot/README.md). This skill covers only what matters for grounding.

**Capture guard.** A refresh refuses a capture that is the portal's not-found page or a truncated stub of the prior capture (under 50% of its characters and 60% of its words), keeps the prior file, records the page as `error` with a `refused:` reason, and lists it at the end of the run (a multi-preset summary shows the count on that preset's FAILED row). A failed fetch also keeps the prior file. Thresholds, evidence and the per-page `--accept-shrinkage ID[,ID...]` override are in the tool README, **Capture guard**. Treat a refused page as a lead, not a failure to silence: read the live page before overriding, because a real upstream cut and a bad source look the same to the tool.

## Why the snapshot exists

The Salesforce Help portal renders in the browser, so `WebFetch`, `curl`, and simple scrapers get back an empty page shell. The PDF compendiums Salesforce publishes each release are huge, hard to grep, and can't be meaningfully diffed. The snapshot replaces them with one markdown file per Help article. Each file's YAML frontmatter carries the article ID, title, release, source URL, area, and fetch date. The files are small, easy to grep, diffable across releases, and precise enough for agents to cite one article at a time.

The snapshot tool (`scripts/doc_snapshot/`) drives a real Chromium through Playwright to render the portal and read each article's text. Each Help area or developer guide it captures is a preset in `scripts/doc_snapshot/presets.yaml`.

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
| `scripts/doc_snapshot/` | The snapshot tool that produces all of the above ([README](../../../scripts/doc_snapshot/README.md)). |
| `scripts/doc_snapshot/presets.yaml` | Every Help area and developer guide captured, per release. `python -m scripts.doc_snapshot list` prints them. |

Each captured article carries this frontmatter:

```yaml
---
article_id: ind.billing_billing_arrangements.htm
title: Manage Billing Arrangements
source_url: https://help.salesforce.com/s/articleView?id=ind.billing_billing_arrangements.htm&type=5&release=262
release: "262"
release_name: "Summer '26"
area: billing
parent_article: ind.billing.htm
fetched_at: "2026-05-11"
---
```

## Developer Guide snapshot (site)

The **Revenue Management Developer Guide** lives in a different documentation system from Help. It moved from the "atlas" viewer to a server-rendered site, `developer.salesforce.com/docs/revenue/revenue-management/guide/`. The snapshot tool's `dev-guide` subcommand (preset `rlm`, `source: site`) captures it into `docs/salesforce/{release}/dev-guide/`, using the same layout as Help.

| Path | Purpose |
|---|---|
| `docs/salesforce/{release}/dev-guide/articles/{page_id}.md` | One captured guide page, markdown body + YAML frontmatter. `page_id` is the site slug (`rlm-get-started`); a 262 or older corpus still uses atlas ids (`rlm_get_started.htm`) |
| `docs/salesforce/{release}/dev-guide/manifest.json` | Machine index: page status, section, parent, `doc_version` (atlas) or `api_version` (site), file path |
| `docs/salesforce/{release}/dev-guide/index.md` | Human index: stats + pages grouped by TOC section |
Cross-references between pages are rewritten to point at sibling `./<page_id>.md` files, so you can follow links inside the corpus. **Frontmatter** carries `page_id`, `title`, `source_url`, `release`, `release_name`, `deliverable`, `section` (the top-level TOC section), `parent_page`, and `fetched_at`.

To refresh the whole guide or a single section, for example after a doc update:

```bash
python -m scripts.doc_snapshot dev-guide --release {release} --guide rlm
python -m scripts.doc_snapshot dev-guide --release {release} --guide rlm --section "Constraint Modeling Language"
```

### Industries Common Resources Developer Guide (`dev-guide-industries`)

Revenue Cloud builds on shared **Industries platform services** that its own dev guide doesn't document: Business Rules Engine (expression sets, decision tables and matrices), Context Service, OmniStudio, Discovery Framework (guided selling), Data Processing Engine/Batch, Decision Explainer, Collections and Recovery, Action Launcher, and Timeline. They're documented in a second guide, Industries Common Resources (`industries_reference` on atlas), which the `industries` preset captures into `docs/salesforce/{release}/dev-guide-industries/` (same layout). At 264 it is read from the site (`industries-common-dev`), articles named by slug; 19 pages (16 Metadata API types such as `meta_decisiontable.htm`, 2 Connect and 1 Tooling page) are not on the site and stay as their atlas capture, kept under their `.htm` ids and listed in `unmapped_legacy_ids`; five thin site pages the guard refused also keep their atlas text. Held pages keep a `legacy_id_map` entry whose slug has no file, so cite their atlas `.htm` id, not the slug (the two held 264 revenue pages below behave the same).

Most of that guide covers other Industries clouds, so the preset captures only the sections listed in its `sections` key in `presets.yaml`. Edit that list to widen or narrow coverage. Ground OmniStudio, BRE, Context Service, Discovery Framework, and Timeline claims here.

Two Help areas sit beside the Revenue areas on the 264 release because DocGen and Context Service transformations depend on them: **`docgen`** (`ind.sf_docgen_*`, Salesforce Document Generation: Context Service mapping, context filters, transformations, plug-ins) and **`dpe`** (`ind.dpe_*`, Data Processing Engine: nodes, context definitions as data sources, JSON writebacks, on-demand runs, monitoring). Their developer reference is the Data Processing Engine section of the industries guide above.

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
`.cursor/skills/revenue-cloud-data-model/domains/usage.md` (rules) and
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

### Cross-release diff

When a release ships, snapshot the matching area, then:

```bash
OLD=262; NEW=264   # the prior and the newly captured release
diff -u docs/salesforce/$OLD/help/articles/ind.billing.htm.md \
        docs/salesforce/$NEW/help/articles/ind.billing.htm.md
```

This surfaces every wording change, rename, or new content. Particularly useful for catching product renames (Revenue Cloud → Agentforce Revenue Management was visible in nearly every 260→262 article diff).

### Verifying a Module 2 v2 claim against the snapshot

Trailhead module work involves making product claims and citing Help articles in the Resources section. Before authoring a passage or accepting one in SME review:

1. Identify the key terms in the claim (object names, feature names, field names).
2. Grep the snapshot for each term.
3. Read the matching article(s) for full context.
4. Confirm the claim matches the article's wording or note the discrepancy.
5. When citing a Help article in Resources, use the article ID from the snapshot's frontmatter — not a guess at the URL.

## Refresh workflow

When Salesforce publishes a new release (for example 266), the snapshot tool's README has the full recipe, under **Add a release**. In outline:

1. `bootstrap --from <current> --to <new> --release-name "<name>"` copies the presets into a new release block; then `help --release <new> --area all --mode discover` discovers every Help area.
2. Read each area's `Discovered N unique articles` line (see **Reading the result** in the README). Before capturing an area, compare a few of its articles with the previous release's corpus. If no article IDs are new and the shared articles' text is unchanged, the area is probably still serving the previous release, so wait.
3. Capture the areas that are ready, and set an `expect_min_articles` floor on each one you verify. Set `doc_version` on atlas dev-guide presets (or `api_version` on site ones, see **Developer guides on the new sites** below) once the new guide is published.
4. Run `check --release <new>` and resolve any hits (see Known limitations). Resolve every page the run listed as refused (not-found: the id moved, so find its new id by title; stub: confirm at the live source, then `--accept-shrinkage <id>` or keep the prior capture) and every errored page reported as no longer in the TOC (retire it or mark it moved).
5. Commit the corpus and the `presets.yaml` change together. `.gitattributes` marks the corpus trees `linguist-generated`, so GitHub collapses them in PR diffs.

6. **Developer guides on the new sites.** The revenue, industries and CLM (Contracts) guides moved off atlas to server-rendered sites (`source: site`; README **Site guides**). The 264 revenue corpus (`rlm`, `docs/salesforce/264/dev-guide/`) was switched in place on 2026-11-25: 1,408 pages captured under their site slugs, with `legacy_id_map` (old atlas id to slug) and `unmapped_legacy_ids` in its manifest and the 1,407 replaced atlas files removed. The 264 industries corpus (`industries`, `docs/salesforce/264/dev-guide-industries/`) was switched the same day, sectioned: 560 pages captured, 545 replaced atlas files removed, a coverage guard (`--accept-uncovered`) naming the 19 atlas-only pages that stay (the Metadata API types are not on the site, so ground those on the atlas text under their `.htm` ids). Five pages stayed on atlas because the site shows only a stub (`connect_resources_data_mapper_execution`, `connect_resources_decision_table_definition_details_patch`/`_post`, `connect_resources_integration_procedure`, `discovery_framework_standard_objects`). The site serves only the current release and has no version selector. A capture refuses unless the guide's `<guide>-pdf-archive.html` page lists the preset's release (and API version) as its newest row, the release number taken from the PDF link (`resources.docs.salesforce.com/264/...`); only when that page is unreadable does it fall back to the example URLs, where it refuses when any `/services/data/vNN.0` it sees is newer than the preset's `api_version` (older ones are "available since" notes: they pass only when the preset's version is also present, else the `probe_page` is fetched once, and with none, or a probe that does not show it, the capture refuses; this applies to every run that saves a manifest, discover-only included), or when none shows the preset's version. The 264 CLM corpus (`contracts`, `docs/salesforce/264/dev-guide-contracts/`, site `docs/revenue/clm-developer/guide/`) was switched in place on 2026-11-29: 199 pages captured, all 198 atlas ids mapped by rename, none unmapped, the 198 replaced atlas files removed. Capture a release's guides **before** the next GA moves the site; after it, older text exists only as PDFs on the guide's `*-pdf-archive.html` page. Set `api_version` on the new release's site presets (bootstrap drops it), read the manifest's `unmapped_legacy_ids` (old atlas ids with no new slug, never guessed) and `legacy_id_map` when re-pointing citations, and delete the replaced atlas articles in the same change. **Held atlas pages (264 revenue guide, checked 2026-11-25):** two pages stayed on their atlas capture because the live site dropped content the atlas text has, and the shrinkage guard refused the replacement: `billing_apex_interface_TaxEngineAdapter_Example.htm` (the site omits the `StandardTaxAdapter` code listing) and `connect_requests_invoice_ingestion_input.htm` (the site omits the JSON examples). Their atlas files are the only copy, are not in `superseded_files`, and stay until the site restores the content (then rerun with `--mode refresh`). The 56 `unmapped_legacy_ids` (32 Apex class/enum/interface pages, 23 `sforce_api_objects_*` pages and `connect_resources_rating_waterfall_post.htm`, which had no atlas file) are retired or moved on the site (their redirect targets return 404); the 55 that have an atlas file keep it, as the only copy.

To compare releases once both are captured, run `diff -u` on the same article ID in each (see **Cross-release diff** above).

## Per-area snapshots

Each functional area in Revenue Cloud has its own root Help article and ID prefix. The areas follow the data-model domains documented in `revenue-cloud-data-model/SKILL.md`, but **not one-to-one**:

1. **Transaction Management is ONE Help area, not four.** Quote / Order / Contract / Asset / Lifecycle articles all share the `ind.qocal_*` prefix (Quote-Order-Contract-Asset-Lifecycle). One snapshot variant captures them all.
2. **Help-portal prefixes are short and idiomatic, not the long domain names.** Rate Management uses `ind.rm_*`, Usage Management uses `ind.um_*`, etc. Always verify with the live sidebar before assuming.

| Data-model domain | Help-portal area | Root article ID | ID prefix |
|---|---|---|---|
| PCM | Product Catalog Management | `ind.product_catalog_introduction.htm` | `ind.product_catalog` |
| Pricing | Pricing (Salesforce Pricing) | `ind.pricing_salesforce_pricing.htm` | `ind.pricing` |
| Rate Management | Rate Management | `ind.rm_rate_management.htm` | `ind.rm` |
| Configurator | Product Configurator | `ind.product_configurator_introduction.htm` | `ind.product_configurator` |
| Transaction Mgmt | Transaction Management (Q/O/C/A/L combined) | `ind.qocal_sales_transactions_rev_cloud.htm` | `ind.qocal` |
| DRO | DRO / Fulfillment | `ind.dro_dynamic_revenue_orchestrator.htm` | `ind.dro` |
| Usage Management | Usage Management | `ind.um_usage_management.htm` | `ind.um` |
| Billing | Billing | `ind.billing.htm` | `ind.billing` |
| **Cross-domain** | **Agentforce for Revenue Cloud** | `ind.rev_agent_overview.htm` | `ind.rev_agent` |
| Approvals | Advanced Approvals | `ind.approvals_advanced_approvals.htm` | `ind.approvals` |
| Collections | Collections and Recovery (own preset and area, `collections`) | `ind.collections.htm` | `ind.collections` |

**Two different "collections" topics.** Collections and Recovery (`ind.collections*`, root `ind.collections.htm`, area `collections`) has 97 articles captured under the `ind.collections` prefix for 264 (no discovery-walk floor is set, so completeness is not verified); they cover setup, data model, console app, portal, payment plans, promise to pay, direct debit, outbound dialer, risk scores and call compliance. Its editions page (`ind.collections_editions_permissions.htm`) lists Financial Services Cloud and Automotive Cloud, not Revenue Cloud, so confirm licensing before promising it on a Revenue Cloud org. Billing's own collections workflow (collection plans on overdue invoices, dunning) is a different set of articles in the `billing` area: `ind.billing_collections.htm`, `ind.billing_collections_overview.htm` and the `ind.billing_collections_*` setup articles. Grep both prefixes for a collections claim.

**Manifest structure.** The shared manifest at `docs/salesforce/{release}/help/manifest.json` carries a top-level `areas` array that accumulates per-area run metadata (root, prefix, snapshot dates, per-area stats). Each article entry in `manifest.articles` is tagged with its `area` for filtering. The `index.md` renders an overall stats table + a per-area coverage summary + per-area captured-articles sections when the manifest covers multiple areas, falling back to the original single-area layout when only one area is captured. Use `manifest.areas` (or `grep area:` on per-article frontmatter) to filter by functional area.

### Agent content is cross-cutting — grep across multiple snapshots

The subagents under **Agentforce for Revenue Cloud** operate inside specific functional areas, and their how-to documentation lives under each area's prefix — not under `ind.rev_agent_*`. Examples:

| Subagent | Topic-reference article (in `ind.rev_agent_*`) | How-to / use-case articles (in functional-area prefix) |
|---|---|---|
| Product Selection | `ind.rev_agent_pcm_topic_product_selection.htm` | `ind.product_catalog_agentforce_*` |
| Product Description Generation | `ind.rev_agent_pcm_topic_product_description_generation.htm` | `ind.product_catalog_agentforce_*` |
| Quote Management | `ind.rev_agent_qocal_topic_quote_management.htm` | `ind.qocal_agentforce_quote_mgmt.htm`, other `ind.qocal_agentforce_*` |
| Consumption Management | `ind.rev_agent_usage_topic_consumption_management.htm` | likely `ind.um_agentforce_*` (verify in the usage snapshot) |
| Invoice Line Explanation | `ind.rev_agent_billing_topic_invoice_line_explanation.htm` | `ind.billing_agentforce_billing_agent.htm`, `ind.billing_agentforce_billingagent_usecase.htm` |
| Billing Collections Management | `ind.rev_agent_topic_billing_collections_management.htm` | `ind.billing_agentforce_*` |
| Billing Inquiries | `ind.rev_agent_topic_billing_inquiries.htm` | `ind.billing_agentforce_*` |

**Implication for validation:** when grounding an agent claim, **grep across ALL captured snapshots**, not just the dedicated agents snapshot. The dedicated snapshot has the topic-reference; the functional-area snapshots have the operating context, setup steps, use cases, and Experience Cloud framing. Example:

```bash
# WRONG — misses ind.qocal_agentforce_quote_mgmt.htm and similar:
grep -l "Quote Management" docs/salesforce/264/help/articles/ind.rev_agent_*.md

# RIGHT — catches both topic-reference and how-to articles:
grep -l "Quote Management" docs/salesforce/264/help/articles/*.md
```

To get full agent coverage you need the `agents` preset (the dedicated area) **plus** every functional area's snapshot. Without the functional-area snapshots, you'll have agent topic descriptions but no how-to / use-case grounding.

**IMPORTANT — don't conflate adjacent domains.** Usage Management (`ind.um_*`) and Rate Management (`ind.rm_*`) are two distinct data-model domains and two distinct Help-portal areas. Pricing (`ind.pricing_*`) and Rate Management (`ind.rm_*`) are similarly distinct. Configurator (`ind.product_configurator_*`) is its own domain — easy to skip past because it has only 4 objects, but the Help portal area is real and covers configuration rules / flows that affect Quote/Order configuration. The `article_id_prefix` filter is a single startswith match, so capturing each requires **its own preset**. That's why `presets.yaml` defines `usage` and `rating` separately: content that spans both needs both snapshots.

To add an area, follow **Add an area** in the [snapshot tool README](../../../scripts/doc_snapshot/README.md).

## Known limitations

- **Data Model articles are thin.** Articles named `ind.*_data_model_*.htm` are usually short (under 500 bytes captured) because the actual ERD is an image. For object schemas, fields, and relationships, use the `revenue-cloud-data-model` skill instead.
- **Article ID renames are silent.** When Salesforce renames an article between releases, the old ID 404s and the new ID may not be obvious. Two examples from 260→262: `ind.billing_milestone.htm` → `ind.billing_milestone_plans.htm`; `ind.billing_payment_terms.htm` is "Create Payment Terms" (its parent "Define Billing Policies and Billability Rules" is at `ind.billing_policies_and_treatments.htm`). When you encounter a 404, search the new release's manifest by title.
- **SObject field names vs. Help labels** diverge. The schema field `ShouldCaptureTaxesAtHeader` is labeled "Capture Taxes at Header" in the Help portal. The field `TaxEngineAddress` is referenced indirectly in articles ("the address used for tax calculation"). When verifying a claim that uses a field name, search by both the field name AND the human label.
- **Image-only content is invisible.** The capture is text-only (innerText). Diagrams, screenshots, and ERDs are not captured. If a Help article relies on an image for the substantive content, the captured markdown is thin.
- **Some articles span multiple Help "tabs"** (notes, considerations, examples). The capture reads only the main article tab, so secondary tabs may be missing. If an article seems incomplete, open it in a browser.
- **Rare glued-link / duplicated-label text artifacts are upstream Salesforce content typos, not extraction bugs.** Confirmed by inspecting the live page: Salesforce's own source HTML sometimes omits the space before a link (`See<a>Create a Constant Resource</a>` renders as "SeeCreate a Constant Resource") or has a callout badge whose label happens to duplicate the paragraph's own leading word ("NOTE Note: ..."). `innerText`-based capture is verbatim by design, so it faithfully reproduces these. Recapturing does not fix them — verify the hit against the live DOM first, then hand-edit the affected article, and only in the active release's corpus; frozen corpora of past releases are left as they are. `python -m scripts.doc_snapshot check [--release {release}]` is a spot-check for the glued-link class (it flags a pattern, not a confirmed defect, and never fails the run) and, with `--release`/`--active`, a gate that fails when an article lacks the source-attribution footer (fix with `backfill-attribution --release {release}`) and on an unreadable file, a BOM before the frontmatter, or frontmatter that never closes (the tool README's `check` row lists the reasons and fixes); run it after any capture/refresh. Hits are rare.
- **`X, formerly X` in release-note `Where:` lines ("Revenue Cloud, formerly Revenue Cloud") is upstream text.** The tool does no brand substitution (inferred from its source; not re-checked against the live page), so a recapture will not change it. `check` lists every instance; do not hand-edit captured files.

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

## Change log

- **2026-11-24** — Added the capture guard: a refresh refuses not-found pages and truncated stubs, keeps the prior file, and reports them; `--accept-shrinkage ID[,ID...]` overrides real shrinkage per page. Errored pages the TOC no longer lists are reported as orphans.
- **2026-10-02** — The `snapshot_*` CumulusCI tasks were replaced by the standalone snapshot tool `scripts/doc_snapshot` (`help`, `dev-guide`, `run`, `check`, `bootstrap`, `list`), with presets in `scripts/doc_snapshot/presets.yaml`. Moves: `tasks/rlm_snapshot_help.py` → `scripts/doc_snapshot/help_portal.py`, `tasks/rlm_snapshot_dev_guide.py` → `scripts/doc_snapshot/dev_guide.py`, and `scripts/ai/check_help_corpus_text_artifacts.py` → `scripts/doc_snapshot/check.py`. Captured output is unchanged apart from the `capture_method` provenance string. The skill now leaves tool mechanics (install, modes, options, reading a discovery, adding areas and releases) to the tool's README, and no longer records per-release counts or readiness, which `list` and each corpus's `index.md` show.
- **2026-09-07** — Added the glued-link/duplicated-label text-artifact known limitation and `scripts/ai/check_help_corpus_text_artifacts.py` spot-check (todo 184). Carved a narrow exception into DO NOT #2 (hand-edit prohibition) for this artifact class, since a refresh cannot fix an upstream typo (PR #412 review).
- **2026-05-11** — Skill created. Initial 262 Billing snapshot covers 171 articles (~440 KB).
