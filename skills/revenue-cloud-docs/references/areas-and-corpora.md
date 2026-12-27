# Help areas, agent content and the corpora's layout

Read this when you need an area's root article or ID prefix, when a claim is about an Agentforce subagent or about
collections, when you filter on frontmatter or the manifest, or when you cite the industries guide. It holds the area
table, the agent article map, the frontmatter and manifest fields, the developer guide's file paths, which industries
pages keep their atlas text, and the five-step check of a Trailhead claim.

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
grep -l "Quote Management" "<skill_dir>/../../docs/salesforce/264/help/articles/"ind.rev_agent_*.md

# RIGHT — catches both topic-reference and how-to articles:
grep -l "Quote Management" "<skill_dir>/../../docs/salesforce/264/help/articles/"*.md
```

To get full agent coverage you need the `agents` preset (the dedicated area) **plus** every functional area's snapshot. Without the functional-area snapshots, you'll have agent topic descriptions but no how-to / use-case grounding.

**IMPORTANT — don't conflate adjacent domains.** Usage Management (`ind.um_*`) and Rate Management (`ind.rm_*`) are two distinct data-model domains and two distinct Help-portal areas. Pricing (`ind.pricing_*`) and Rate Management (`ind.rm_*`) are similarly distinct. Configurator (`ind.product_configurator_*`) is its own domain — easy to skip past because it has only 4 objects, but the Help portal area is real and covers configuration rules / flows that affect Quote/Order configuration. The `article_id_prefix` filter is a single startswith match, so capturing each requires **its own preset**. That's why `presets.yaml` defines `usage` and `rating` separately: content that spans both needs both snapshots.

To add an area, follow **Add an area** in the [snapshot tool README](../../../scripts/doc_snapshot/README.md).

## Frontmatter of a captured Help article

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

## Developer guide pages

| Path | Purpose |
|---|---|
| `docs/salesforce/{release}/dev-guide/articles/{page_id}.md` | One captured guide page, markdown body + YAML frontmatter. `page_id` is the site slug (`rlm-get-started`); a 262 or older corpus still uses atlas ids (`rlm_get_started.htm`) |
| `docs/salesforce/{release}/dev-guide/manifest.json` | Machine index: page status, section, parent, `doc_version` (atlas) or `api_version` (site), file path |
| `docs/salesforce/{release}/dev-guide/index.md` | Human index: stats + pages grouped by TOC section |

Cross-references between pages are rewritten to point at sibling `./<page_id>.md` files, so you can follow links inside the corpus. **Frontmatter** carries `page_id`, `title`, `source_url`, `release`, `release_name`, `deliverable`, `section` (the top-level TOC section), `parent_page`, and `fetched_at`.

## Industries Common Resources Developer Guide (`dev-guide-industries`)

Revenue Cloud builds on shared **Industries platform services** that its own dev guide doesn't document: Business Rules Engine (expression sets, decision tables and matrices), Context Service, OmniStudio, Discovery Framework (guided selling), Data Processing Engine/Batch, Decision Explainer, Collections and Recovery, Action Launcher, and Timeline. They're documented in a second guide, Industries Common Resources (`industries_reference` on atlas), which the `industries` preset captures into `docs/salesforce/{release}/dev-guide-industries/` (same layout). At 264 it is read from the site (`industries-common-dev`), articles named by slug; 19 pages (16 Metadata API types such as `meta_decisiontable.htm`, 2 Connect and 1 Tooling page) are not on the site and stay as their atlas capture, kept under their `.htm` ids and listed in `unmapped_legacy_ids`; five thin site pages the guard refused also keep their atlas text (`connect_resources_data_mapper_execution`, `connect_resources_decision_table_definition_details_patch`/`_post`, `connect_resources_integration_procedure`, `discovery_framework_standard_objects`). Held pages keep a `legacy_id_map` entry whose slug has no file, so cite their atlas `.htm` id, not the slug (the two held 264 revenue pages, in [`refresh-and-capture.md`](refresh-and-capture.md), behave the same).

Most of that guide covers other Industries clouds, so the preset captures only the sections listed in its `sections` key in `presets.yaml`. Edit that list to widen or narrow coverage. Ground OmniStudio, BRE, Context Service, Discovery Framework, and Timeline claims here.

Two Help areas sit beside the Revenue areas on the 264 release because DocGen and Context Service transformations depend on them: **`docgen`** (`ind.sf_docgen_*`, Salesforce Document Generation: Context Service mapping, context filters, transformations, plug-ins) and **`dpe`** (`ind.dpe_*`, Data Processing Engine: nodes, context definitions as data sources, JSON writebacks, on-demand runs, monitoring). Their developer reference is the Data Processing Engine section of the industries guide above.

## Checking a Trailhead claim against the snapshot

Trailhead module work involves making product claims and citing Help articles in the Resources section. Before authoring a passage or accepting one in SME review:

1. Identify the key terms in the claim (object names, feature names, field names).
2. Grep the snapshot for each term.
3. Read the matching article(s) for full context.
4. Confirm the claim matches the article's wording or note the discrepancy.
5. When citing a Help article in Resources, use the article ID from the snapshot's frontmatter — not a guess at the URL.
