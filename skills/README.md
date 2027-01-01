# AI Agent Skills — Discovery Index

These skills are **plain markdown files** usable by any AI agent (Cursor,
Claude Code, GitHub Copilot, Codex, Windsurf, Aider, or any tool that
can read files). They live here, in `skills/`, one folder per skill,
and have no Cursor-specific dependencies.

## Start here

In a clone, read [AGENTS.md](../AGENTS.md) for the shared safety rules, then choose a
capability below. Not sure what your setup can run? Start with
[setup-tiers](setup-tiers/SKILL.md): it checks what you have and says which skills are
usable. To connect an org, use [setup](setup/SKILL.md): it installs only what is missing, and
asks first.

Most skills can be read and planned from with the skill files alone, and no org connection;
a skill's **Needs** line says when it asks for more, even to plan.
Running a tool or changing an org needs what that line names, which is
often the repository's scripts, metadata and datasets outside the skill's own folder: a
plugin install or a clone carries those, a zip or installer copy of the skills does not.
Some skills also carry an **Org needs** line under the Needs line. It points to the skill's
`references/org-needs.md`: things the org itself must hold before the skill's commands and
scripts run, with read-only queries that show them. A skill with no such line has not been
checked for this, unless its front matter says `org_needs: "none"`.
Private artifacts and PMOS are optional; neither is needed to use this catalog.

## Skill Router

**Needs** shows the setup a skill asks for as `minimum → full`, or one door when they are
the same. The first door is what you need to read the skill and plan from it; the second is
what every step needs. Doors: `knowledge` is these skill files; `mcp` is a Salesforce MCP
Server connector on a prepared org; `workstation` is the `sf` CLI or Python, and the
repository files a step names (plugin or clone); `build` is a full clone with the build
toolchain (the `toolchain` skill), and includes `workstation`.

<!-- BEGIN GENERATED: skill index (scripts/ai/generate_skill_manifest.py; edit each skill's SKILL.md metadata) -->

[Knowledge and APIs](#knowledge-and-apis) ·
[Configuration and pricing](#product-configuration-and-pricing) ·
[Transactions and usage](#transactions-usage-and-documents) ·
[Environment builds](#environment-builds-and-data) ·
[Enablement](#demos-and-enablement) ·
[Repository maintenance](#repository-maintenance) ·
[Optional integrations](#optional-maintainer-integrations)

### Knowledge and APIs

| I need to... | Skill | Needs | Entry Point |
|-------------|-------|-------|-------------|
| Use Revenue Cloud REST APIs | Business APIs | knowledge → workstation | [rlm-business-apis/SKILL.md](rlm-business-apis/SKILL.md) |
| Understand RLM objects/relationships | Revenue Cloud Data Model | knowledge → workstation | [revenue-cloud-data-model/SKILL.md](revenue-cloud-data-model/SKILL.md) |
| Ground claims against Salesforce Help | Revenue Cloud Docs | knowledge → workstation | [revenue-cloud-docs/SKILL.md](revenue-cloud-docs/SKILL.md) |
| Set up, query, author, or troubleshoot Salesforce Contracts CLM | Salesforce Contracts | knowledge → build | [salesforce-contracts/SKILL.md](salesforce-contracts/SKILL.md) |

### Product configuration and pricing

| I need to... | Skill | Needs | Entry Point |
|-------------|-------|-------|-------------|
| Edit/ship/debug Constraint models (CML) — configurator bundle rules, `.ffxblob` | Constraint Models | knowledge → build | [constraint-models/SKILL.md](constraint-models/SKILL.md) |
| Read/extend/apply/deploy/upgrade Context Definitions; inspect/validate context plans | Context Service | knowledge → build | [context-service/SKILL.md](context-service/SKILL.md) |
| Read, author, deploy, run and monitor **DPE definitions** (BatchCalcJobDefinition); compute document totals and groups with a context transformation | Data Processing Engine | knowledge → workstation | [data-processing-engine/SKILL.md](data-processing-engine/SKILL.md) |
| Inspect/author/manage, refresh, diagnose, or verify decision tables | Decision Tables | knowledge → build | [decision-tables/SKILL.md](decision-tables/SKILL.md) |
| Author/CRUD Expression Sets (Connect/Metadata API) and build step overlays | Expression Sets | knowledge → build | [expression-sets/SKILL.md](expression-sets/SKILL.md) |
| Find out why a price is wrong, missing or stale: symptom table, waterfall, price logs, Operations Console, headless checks, Force/System/Skip, runtime limits | Pricing Debug | knowledge → build | [pricing-debug/SKILL.md](pricing-debug/SKILL.md) |
| Configure pricing elements (Aggregate Price, discounts, Price Revision, DDS, …), element ordering, versions, activation and procedure plans | Pricing Procedures | knowledge → build | [pricing-procedures/SKILL.md](pricing-procedures/SKILL.md) |
| Set up Salesforce Pricing in an org: enablement, permissions, price/cost books, adjustment schedules, recipes, proration, revision policies, pricing actions | Pricing Setup | knowledge → build | [pricing-setup/SKILL.md](pricing-setup/SKILL.md) |
| Wire pricing recipes, recipe-table mappings, procedure plans and overlays in this repo's build order | Pricing Wiring | knowledge → build | [pricing-wiring/SKILL.md](pricing-wiring/SKILL.md) |
| **Load a product catalog** and change it in an org: plan load and its checks, attribute and image edits, browsing and qualification setup, the search index and facets, product deep clone, reading each back | Product Catalog Loading | knowledge → build | [product-catalog-loading/SKILL.md](product-catalog-loading/SKILL.md) |
| Model a product catalog: product vs attribute vs component, bundles and cardinality, classifications, selling models, lifecycle flags, catalogs and categories | Product Catalog Modeling | knowledge → workstation | [product-catalog-modeling/SKILL.md](product-catalog-modeling/SKILL.md) |
| Create, apply, verify and revert a Unified Promotion post-spin (manual, never in a build); why a promotion did or did not match a line | Promotions | knowledge → build | [promotions/SKILL.md](promotions/SKILL.md) |

### Transactions, usage and documents

| I need to... | Skill | Needs | Entry Point |
|-------------|-------|-------|-------------|
| Model, build, run or verify **Advanced Approvals**: sign-off matrices, cumulative levels, chains, submit/review/recall, the shipped quote approval | Advanced Approvals | knowledge → build | [advanced-approvals/SKILL.md](advanced-approvals/SKILL.md) |
| Model and verify **amend, swap, cancel and renew** on sold assets: change policies, where prices and attributes land, credits, end-to-end tests | Asset Lifecycle Changes | knowledge → workstation | [asset-lifecycle-changes/SKILL.md](asset-lifecycle-changes/SKILL.md) |
| Run and verify **invoicing and tax after billing setup**: billing schedules, invoice runs and previews, invoice documents, void and rebill, tax engines and treatments, balance checks | Billing Operations | knowledge → workstation | [billing-operations/SKILL.md](billing-operations/SKILL.md) |
| **Settle and account for invoices**: payments and payment runs, application rules, refunds, credit and debit memos, write-offs, legal entities, period close, ledger rules and journals | Billing Payments | knowledge → workstation | [billing-payments/SKILL.md](billing-payments/SKILL.md) |
| Set up **billing**: billing frequency vs selling model, advance or arrears treatments, milestone billing for services, payment terms and the approval, what the repo's billing build ships | Billing Setup | knowledge → workstation | [billing-setup/SKILL.md](billing-setup/SKILL.md) |
| Run **collections** on Billing: collection plans and items, promises to pay, dunning, late fees, disputes, write-offs, the specialist permission model and personas, the repo's collections tier and dashboard, reading collections data safely | Collections | knowledge → workstation | [collections/SKILL.md](collections/SKILL.md) |
| Create/modify `.docx` templates + DocumentTemplate lifecycle | Document Generation | knowledge → build | [document-generation/SKILL.md](document-generation/SKILL.md) |
| Design/create/load CSV/SFDMU DRO plans and maintain existing fulfillment configuration | DRO Plans | knowledge → build | [dro-plans/SKILL.md](dro-plans/SKILL.md) |
| Author, debug, and validate OmniDataTransform (ODT) mappers | ODT Authoring | knowledge → workstation | [odt-authoring/SKILL.md](odt-authoring/SKILL.md) |
| Model **negotiation or bid rounds** as quote versions: deep clone a quote, what carries over, an internal-only round, per-round discounts and approvals, which round syncs and becomes the order; split a quote into several orders; custom fields across the opportunity sync | Quote Negotiation Rounds | knowledge → workstation | [quote-negotiation-rounds/SKILL.md](quote-negotiation-rounds/SKILL.md) |
| Build / verify a multi-year group **ramp** quote + per-segment (compound) uplift | Ramped Quotes | knowledge → workstation | [ramped-quotes/SKILL.md](ramped-quotes/SKILL.md) |
| Set up rate cards, tiers, rating and rating discovery procedures for usage products | Rate Management | knowledge → build | [rate-management/SKILL.md](rate-management/SKILL.md) |
| Create renewal-ready assets across the 4 expiry windows + layer lifecycle event history | Renewal Asset Creation | workstation → build | [renewal-asset-creation/SKILL.md](renewal-asset-creation/SKILL.md) |
| Generate, inspect, continue, or verify transaction demo data | Transaction Data Harness | workstation | [txn-data-harness/SKILL.md](txn-data-harness/SKILL.md) |
| Configure or use the quote/order **line editor** (columns, Adjustment Type, groups, action buttons, Instant Pricing, auto-refresh, configure from a line, amendment lines) | Transaction Line Editor | knowledge → build | [transaction-line-editor/SKILL.md](transaction-line-editor/SKILL.md) |
| Build, rate, and verify metered consumption demos; set up usage resources and policies | Usage & Consumption | knowledge → build | [usage-consumption/SKILL.md](usage-consumption/SKILL.md) |

### Environment builds and data

| I need to... | Skill | Needs | Entry Point |
|-------------|-------|-------|-------------|
| Write or review Apex classes and tests (sharing, Id validation, bulk safety), or an anonymous `scripts/apex/` script (`apex-authoring/references/anonymous-scripts.md`) | Apex Authoring | knowledge → workstation | [apex-authoring/SKILL.md](apex-authoring/SKILL.md) |
| Harden Apex CRUD/FLS (USER_MODE) + permission-set self-sufficiency | Apex Security Hardening | knowledge → workstation | [apex-security-hardening/SKILL.md](apex-security-hardening/SKILL.md) |
| Run build harness profiles/resume/report | Build Harness | build | [build-harness/SKILL.md](build-harness/SKILL.md) |
| Work with CCI tasks/flows/CLI, or clean expired orgs and stale SF auth; preview or empty an org's Recycle Bin (`cci-orchestration/references/recycle-bin.md`); write a Python CCI task class (`cci-orchestration/references/custom-task-authoring.md`) | CCI Orchestration | knowledge → build | [cci-orchestration/SKILL.md](cci-orchestration/SKILL.md) |
| Run Apex or sf CLI against repo-built orgs from a runner with no repo checkout (refresh decision tables, default app, Einstein and Agentforce enablement) | Headless Org Operations | knowledge → workstation | [headless-org-operations/SKILL.md](headless-org-operations/SKILL.md) |
| Write or review Lightning Web Components (bindings, ARIA, Jest, lint) | LWC Authoring | knowledge → workstation | [lwc-authoring/SKILL.md](lwc-authoring/SKILL.md) |
| Reach an org through the Salesforce MCP Server connector (`references/mcp-door.md`), or stand up / inspect / debug the build's MCP surface (hosted + custom servers, ECA, proxy) | MCP Integration | knowledge → build | [mcp-integration/SKILL.md](mcp-integration/SKILL.md) |
| Write or run an overlay pack (`pack.yml` manifest, loader, post-deploy component check) that loads a private build onto a base build | Overlay Pack | knowledge → build | [overlay-pack/SKILL.md](overlay-pack/SKILL.md) |
| Build a PDE org through the build harness, or resume an interrupted one | PDE Org Build | build | [pde-org-build/SKILL.md](pde-org-build/SKILL.md) |
| Add new code, features, metadata; capture/apply UX drift from org (`repo-integration/references/ux-assembly-retrieve.md`) | Repository Integration | workstation → build | [repo-integration/SKILL.md](repo-integration/SKILL.md) |
| Write Robot Framework tests | Robot Testing | knowledge → build | [robot-testing/SKILL.md](robot-testing/SKILL.md) |
| Validate / refresh / certify the ERD against orgs and the platform's schema definitions | Schema Validation | workstation → build | [schema-validation/SKILL.md](schema-validation/SKILL.md) |
| Get connected: sign in to an org, install only what is missing, run a read-only check | Setup | knowledge → workstation | [setup/SKILL.md](setup/SKILL.md) |
| Find out what this setup can do: which doors are open and which skills are usable | Setup Tiers | knowledge | [setup-tiers/SKILL.md](setup-tiers/SKILL.md) |
| Create/modify SFDMU data plans | SFDMU Data Plans | knowledge → build | [sfdmu-data-plans/SKILL.md](sfdmu-data-plans/SKILL.md) |
| Set up, audit, update or verify the local dev toolchain (incl. managed workstations) | Toolchain | knowledge → build | [toolchain/SKILL.md](toolchain/SKILL.md) |
| Debug a build/deploy failure | Troubleshooting | knowledge → build | [troubleshooting/SKILL.md](troubleshooting/SKILL.md) |

### Demos and enablement

| I need to... | Skill | Needs | Entry Point |
|-------------|-------|-------|-------------|
| Prep a clone as a DF Hands-On workshop org (capture/replay seeded quotes+config, verify before templating) | DF Workshop Setup | workstation → build | [df-workshop-setup/SKILL.md](df-workshop-setup/SKILL.md) |
| Plan a Revenue Cloud implementation from a customer's commercial source (quoting spreadsheet, price list, web store, policies, PRD): mapping, knowledge sources, golden tests, build order, acceptance chain, phases, sessions, prediction ledger | Implementation Planning | knowledge → build | [implementation-planning/SKILL.md](implementation-planning/SKILL.md) |
| Generate the QuantumBit demo-script canvas (per-release) | QB Demo Script Generator | workstation | [qb-demo-script/SKILL.md](qb-demo-script/SKILL.md) |
| Author/update enablement exercises | Release Enablement | knowledge → workstation | [release-enablement/SKILL.md](release-enablement/SKILL.md) |

### Repository maintenance

| I need to... | Skill | Needs | Entry Point |
|-------------|-------|-------|-------------|
| Process PR reviews / run the pre-merge audit (completeness sweeps) | Audit Review | workstation → build | [audit-review/SKILL.md](audit-review/SKILL.md) |
| Review docs before merge | Doc Consistency | workstation → build | [doc-consistency/SKILL.md](doc-consistency/SKILL.md) |
| Create, update, register, or test AI-agent skills | Skill Authoring | workstation → build | [skill-authoring/SKILL.md](skill-authoring/SKILL.md) |

### Optional maintainer integrations

Use these only when you have access to the corresponding private repository.
Public contributions follow [CONTRIBUTING.md](../CONTRIBUTING.md); no private
tracker or sibling clone is required.

| I need to... | Skill | Needs | Entry Point |
|-------------|-------|-------|-------------|
| Cross-repo skill manifest (PMOS ↔ Foundations) | PMOS Integration | knowledge → workstation | [pmos-integration/SKILL.md](pmos-integration/SKILL.md) |
| Find, claim or close durable work items across workstations and agents | Todo Tracker | workstation | [todo-tracker/SKILL.md](todo-tracker/SKILL.md) |

<!-- END GENERATED: skill index -->

## Script Reference

Helper scripts are documented, with options and examples, in the skill that owns them.
Read it rather than guessing flags:

| Scripts | Owning skill |
|---------|--------------|
| `scripts/build_harness/*` (local and isolated builds, CLI and TUI) | `build-harness` |
| `scripts/docgen/*` (template scripts; install its `requirements.txt` first) | `document-generation` |
| `skills/document-generation/scripts/*` (ODT scripts) | `document-generation` |
| `scripts/erd/*` | `schema-validation` |
| `skills/context-service/scripts/*` | `context-service` |
| `skills/expression-sets/scripts/*` | `expression-sets` → `toolkit-scripts.md` |
| `tasks/rlm_cml.py`, `skills/constraint-models/scripts/*` | `constraint-models` |
| `scripts/ux/*` | `repo-integration` |
| `skills/renewal-asset-creation/scripts/*` | `renewal-asset-creation` → `toolkit-scripts.md` |
| `skills/decision-tables/scripts/*` | `decision-tables` → `toolkit-scripts.md` |
| `skills/mcp-integration/scripts/*` | `mcp-integration` → `client-tooling.md` |
| `skills/txn-data-harness/scripts/*` | `txn-data-harness` |
| `tasks/rlm_empty_recycle_bin.py` | `cci-orchestration` → `recycle-bin.md` |
| `skills/cci-orchestration/scripts/*` | `cci-orchestration` → `recycle-bin.md` |
| `skills/apex-security-hardening/scripts/*` | `apex-security-hardening` |
| `skills/robot-testing/scripts/*` | `robot-testing` → `live-ui-checks.md` |
| `scripts/build_stamp/*` | `build-harness` |
| `scripts/verify_org_state.py` | `skill-authoring` (Org read-back) |
| `scripts/report_org_needs.py` | `setup` (Finish), `skill-authoring` → `front-matter.md` (Org needs) |
| `scripts/ai/build_skills_zip.py`, `check_script_contract.py`, `check_skill_coverage.py`, `check_skill_packaging.py`, `sync_skill_copies.py` | `skill-authoring` |
| `skills/setup-tiers/scripts/*` | `setup-tiers` |
| `scripts/ai/propose_skill_doors.py` | `skill-authoring` (Choosing doors) |
| `skills/implementation-planning/scripts/*` | `implementation-planning` |
| `scripts/df_workshop/*` | `df-workshop-setup` |
| `scripts/ai/query_erd.py` | `revenue-cloud-data-model` |
| `skills/data-processing-engine/scripts/*` | `data-processing-engine` |
| `scripts/doc_snapshot/*` | `revenue-cloud-docs` |
| `scripts/ai/skill_manifest.py`, `generate_skill_manifest.py` | `pmos-integration` |
| `scripts/ai/check_branch_scope.py` | `audit-review` → **Step −1** |
| `scripts/ai/pr_review.py` | **Responding to Automated PR Reviews** in `AGENTS.md` |
| `scripts/ai/pr_gate.py`, `generate_cci_reference.py`, `check_plan_readme_consistency.py`, `generate_plan_readme.py`; `scripts/validate_sfdmu_v5_datasets.py` | **Pre-merge checklists** in `AGENTS.md` |

## Help Area to Owning Skill

Route by the prefix of a 264 Help article id (`docs/salesforce/264/help/articles/`).
"No owner yet" means no skill covers the area; start from
[revenue-cloud-docs] and the Help snapshot.

| Help prefix or cluster | Owning skill |
|------------------------|--------------|
| `ind.pricing_` | [pricing-setup] (org setup), [pricing-procedures] (elements, plans), [pricing-debug] (waterfall, logs, runtime) |
| `ind.product_` | [product-catalog-modeling]; loading, search index, deep clone: [product-catalog-loading]; configurator rules: [constraint-models] |
| `ind.qocal_` | [transaction-line-editor], [quote-negotiation-rounds], [asset-lifecycle-changes], [ramped-quotes] as the topic fits; API calls: [rlm-business-apis] |
| `ind.billing_` setup (policies, treatments, milestones, terms) | [billing-setup] |
| `ind.billing_` runtime | Invoicing and tax: [billing-operations]; payments, memos, accounting periods and the ledger: [billing-payments]; `ind.billing_collections_*`, dunning, disputes: [collections] |
| `ind.rm_` (rate management) | [rate-management] |
| `ind.um_` (usage management) | [usage-consumption] (setup: `usage-setup.md`; demos: `SKILL.md`) |
| `ind.dro_` | [dro-plans] |
| `ind.approvals_` | [advanced-approvals] |
| `ind.sf_contracts_` | [salesforce-contracts] |
| `ind.collections_` (Collections and Recovery, FSC and Automotive; not Billing's `ind.billing_collections_*`, which belongs to [collections]) | No owner yet; see revenue-cloud-docs |
| `ind.rev_agent_` (Agentforce for Revenue Cloud) | No owner yet; see revenue-cloud-docs |
| Configurator customization (beyond CML rules) | No owner yet; see revenue-cloud-docs |

Cross-cutting topics:

| Topic | Start here |
|-------|------------|
| Promotions | [promotion-execution]; `ind.pricing_promotion_execution_element` |
| Product discovery | [discovery-procedures] (browse prices), [product-catalog-modeling] |
| Qualification rules | [expression-sets] (QualificationProcedure type) |
| Multi-currency | [import-export-and-bulk-data] |
| PRM and partner setup (`prm` flag, `prepare_prm` flow) | [feature-flags] |
| Place Sales Transaction API | [rlm-business-apis] |

[revenue-cloud-docs]: revenue-cloud-docs/SKILL.md
[pricing-setup]: pricing-setup/SKILL.md
[promotions]: promotions/SKILL.md
[pricing-procedures]: pricing-procedures/SKILL.md
[pricing-debug]: pricing-debug/SKILL.md
[product-catalog-loading]: product-catalog-loading/SKILL.md
[product-catalog-modeling]: product-catalog-modeling/SKILL.md
[constraint-models]: constraint-models/SKILL.md
[transaction-line-editor]: transaction-line-editor/SKILL.md
[quote-negotiation-rounds]: quote-negotiation-rounds/SKILL.md
[asset-lifecycle-changes]: asset-lifecycle-changes/SKILL.md
[ramped-quotes]: ramped-quotes/SKILL.md
[rlm-business-apis]: rlm-business-apis/SKILL.md
[billing-setup]: billing-setup/SKILL.md
[billing-operations]: billing-operations/SKILL.md
[billing-payments]: billing-payments/SKILL.md
[collections]: collections/SKILL.md
[usage-consumption]: usage-consumption/SKILL.md
[rate-management]: rate-management/SKILL.md
[dro-plans]: dro-plans/SKILL.md
[advanced-approvals]: advanced-approvals/SKILL.md
[salesforce-contracts]: salesforce-contracts/SKILL.md
[promotion-execution]: pricing-procedures/references/elements/promotion-execution.md
[discovery-procedures]: pricing-procedures/references/discovery-procedures.md
[expression-sets]: expression-sets/SKILL.md
[import-export-and-bulk-data]: pricing-setup/references/import-export-and-bulk-data.md#adding-a-currency
[feature-flags]: cci-orchestration/references/feature-flags.md

Pricing skill split: pricing-setup is org setup (books, schedules, recipes);
pricing-procedures is procedure elements, versions and plans; pricing-debug is why a
price is wrong and what a run did; pricing-wiring is this
repo's build sequencing; expression-sets is generic expression-set CRUD and
overlays, including non-pricing procedures.

## How Skills Are Structured

Every top-level `SKILL.md` starts with YAML `name` and `description` fields
for discovery: the name matches its directory, and the description explains
what the skill does and when to use it. See the
[authoring requirements](skill-authoring/SKILL.md#discovery-metadata) for the
format and validation constraints. Native discovery paths vary by agent;
the router above remains a plain-file entry point. The repository includes
per-skill links under `.agents/skills/` and `.claude/skills/` to the folders here; see
[native discovery setup and verification](../docs/guides/agent-skill-discovery.md).

Each top-level skill should include the sections below. **Quick Rules** and
**Validation Checks** are required in every skill; a skill that guides writes
to an org also needs an **Org read-back** under Validation Checks and sets
`writes_org: "true"` and `org_needs` in its `metadata`. **DO NOT** is present in most skills;
**Entry Conditions** and **Examples** are the target structure for new skills,
and existing skills are being migrated to add them incrementally:
1. **Quick Rules** — 5-8 numbered rules at the top for fast reference
2. **DO NOT** — explicit safety constraints for that topic
3. **Entry Conditions** — when to read the skill and when to use adjacent guidance
4. **Main content** — tables, code examples, decision guides
5. **Examples** — concrete usage patterns
6. **Validation Checks** — commands and review checks to run before commit/PR, with
   an **Org read-back** subsection when the skill guides writes to an org
7. **Sub-files** — detailed reference split into separate files in `references/` (read on demand)

For the full lifecycle checklist, read `skill-authoring/SKILL.md`.

## File-Specific Rules (Cursor Only)

Rules in `.cursor/rules/` auto-inject when Cursor edits matching files.
Non-Cursor agents can read these files directly or use the equivalent skill:

This table is the canonical list; `AGENTS.md` does not repeat it.

| Rule | Triggers On | Equivalent Skill |
|------|-------------|------------------|
| `analysis-artifacts.mdc` | (always applies) | *(stand-alone — AI-generated working docs go in `.agents/artifacts/` under `todos/attachments/<id>/`, an existing `topics/<slug>/` or else `inbox/`; never its root or the public repo)* |
| `sfdmu-export-json.mdc` | `**/export.json` | `sfdmu-data-plans/SKILL.md` |
| `sfdmu-csv-data.mdc` | `datasets/sfdmu/**/*.csv` | `sfdmu-data-plans/SKILL.md` |
| `cci-task-definitions.mdc` | `cumulusci.yml` | `cci-orchestration/SKILL.md` |
| `cci-python-tasks.mdc` | `tasks/**/*.py` | `cci-orchestration/references/custom-task-authoring.md` |
| `apex-scripts.mdc` | `scripts/apex/**/*.apex` | `apex-authoring/references/anonymous-scripts.md` |
| `apex-classes.mdc` | `unpackaged/**/*.cls`, `force-app/**/*.cls` | `apex-authoring/SKILL.md` (placement: `repo-integration/SKILL.md`) |
| `lwc-components.mdc` | `unpackaged/**/lwc/**/*.{html,js}`, `force-app/**/lwc/**/*.{html,js}` | `lwc-authoring/SKILL.md` (placement: `repo-integration/SKILL.md`) |
| `ux-templates.mdc` | `templates/**` | `repo-integration/SKILL.md` |
| `robot-tests.mdc` | `robot/**/*.robot`, `robot/**/*.py` | `robot-testing/SKILL.md` |
| `doc-review.mdc` | `cumulusci.yml`, `tasks/**/*.py`, `datasets/sfdmu/**/export.json`, `datasets/sfdmu/**/*.csv`, `robot/**/*.robot`, `skills/**/*.md` | `doc-consistency/SKILL.md` |
| `context-plans.mdc` | `datasets/context_plans/**/*.json` | `context-service/SKILL.md` |
