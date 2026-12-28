# Revenue Cloud Base Foundations: The Build Process

**How `prepare_rlm_org` Stands Up a Fully Configured Revenue Cloud Org**

> Audience: Semi-technical stakeholders, enablement engineers, and new team members
> Last Updated: November 2026 | Salesforce Release 264 (Winter '27) | API v68.0
>
> Release-specific notes below that name 262 explicitly (the CRM Analytics
> enablement change, the `RateCardEntry` DML regression) record when a behavior
> changed and are kept as written; they have not been re-verified on 264.

---

## What This Document Covers

Revenue Cloud Base Foundations automates the creation and configuration of Salesforce Revenue Lifecycle Management (RLM) environments. The centerpiece of this automation is the `prepare_rlm_org` flow — a 37-step orchestration (numbered 1–38; there is no step 34) that transforms a bare Salesforce org into a fully functional Revenue Cloud environment, complete with product catalogs, pricing engines, billing configurations, and more.

This guide walks through that build process from start to finish, explaining not just *what* happens at each stage, but *why* each step exists and how the pieces fit together. Whether you're onboarding to the team, preparing a demo environment, or troubleshooting a failed build, this document gives you the full picture.

---

## The Technology Behind the Build

Before diving into the flow itself, it helps to understand the tools that power it.

**CumulusCI (CCI)** is the orchestration engine. Think of it as the conductor of the orchestra — it defines the order of operations, manages dependencies between steps, and provides the runtime for executing tasks against a Salesforce org. Every step in `prepare_rlm_org` is either a CCI task (a single unit of work) or a CCI flow (a sequence of tasks grouped together).

**SFDMU (Salesforce Data Move Utility) v5** handles most CSV-based data loading. When the build needs to insert product catalogs, pricing records, billing configurations, or other structured data, SFDMU reads CSV files from the repository and loads them into the org. Version 5 is critical — it introduced breaking changes from v4, and all our data plans are built for v5's composite key patterns. Some data is loaded via other mechanisms: constraint models use the custom CML import task (`tasks/rlm_cml.py`), and Procedure Plan Definitions are created via the Salesforce Connect REST API.

**Salesforce DX / sf CLI** handles metadata deployment — pushing configuration, custom objects, permission sets, and other metadata to the org.

**Python** powers the custom task classes that wrap SFDMU operations, manage context definitions, handle constraint model imports, and perform other specialized work.

**Robot Framework** drives browser automation for a handful of Salesforce Setup UI configurations — mostly revenue settings switches with no Metadata API field. At least three of them can be set by a metadata deploy: Default Catalog and Design Document Templates [Measured: 2026-12-24, 264, default Enterprise scratch], which this build still sets in the browser, and Timeline (`enableTimelinePref` in `unpackaged/pre/2_settings/Industries.settings-meta.xml`) [Repo], whose browser step still runs on `billing_ui` builds other than TSO and skips when Timeline is already on.

---

## Feature Flags: How the Build Adapts

One of the most important concepts to understand is that `prepare_rlm_org` is not a fixed sequence — it's a *conditional* sequence controlled by more than 40 feature flags (booleans under `project.custom`). These flags live in `cumulusci.yml` under `project.custom` and determine which steps execute for a given build.

For example, if you're building an org that doesn't need billing capabilities, you set `billing: false`, `billing_ui: false` and `ux: false` (the billing components and the app's billing pages need `billing`) and the entire billing data load, activation, and settings deployment is skipped. If you want the QuantumBit product dataset (the default demo data shape), `qb: true` enables it. If you're building a Trialforce Source Org for trial generation, `tso: true` activates additional permission sets and metadata bundles specific to that org type.

Not every combination works. The build's first task, `check_flag_rules` (`prepare_core` step 0), stops a build whose flags contradict each other and says which to change: see [Contradicting flags](build-harness.md#contradicting-flags).

This flag-driven design means a single flow definition serves dozens of different org configurations — from minimal developer scratch orgs to fully loaded demo environments to Trialforce Source Orgs.

The most commonly used flags and their defaults:

- **qb: true** — Enables the QuantumBit product dataset (the primary demo data shape)
- **billing: true** — Billing terms, schedules, legal entities, GL accounts
- **tax: true** — Tax policies, treatments, and the tax engine
- **dro: true** — Dynamic Revenue Orchestration fulfillment plans
- **rating: true** — Usage-based rating design-time data
- **rates: true** — Rate cards and rate card entries
- **clm: true** — Enables CLM permission set licenses and CLM context definition extensions; CLM reference data additionally requires `clm_data: true` (defaults to `false`)
- **prm: true** — Partner Relationship Management
- **docgen: true** — Document Generation templates
- **constraints: true** — Constraint Builder / product configuration rules
- **tso: false** — Trialforce Source Org mode (off by default for dev orgs)
- **quantumbit: true** — The QuantumBit brand: theme, logos, the demo setup guide on the Home page
- **badger: false** — The Badger brand (manufacturing demo). Turn `quantumbit` off with it: an org can have one brand
- **mfg_core: false** — The manufacturing core; needs `constraints` and the `ent-mfg` scratch shape, which has multiple currencies
- **mfg: false** — The manufacturing data, in place of the qb data or beside it. With `dro` on, it needs `mfg_core`
- **mfg_docgen: false** — The manufacturing document templates; needs `docgen`
- **mfg_aaf: false** — Manufacturing account forecasting, metadata and data; needs `mfg` and `mfg_core`
- **mfg_rebates: false** — The rebate calculation job, one sample rebate program and the Rebates app; needs `mfg_core` and `analytics`
- **mfg_guidedselling: false** — Manufacturing guided selling questions, scripts and product fields; needs `guidedselling`, `mfg` and `index_and_search`

---

## The Build Process: Phase by Phase

The 37 steps of `prepare_rlm_org` can be understood as eight logical phases. Each phase builds on the previous one — you can't load product data before the metadata that defines those objects is deployed, and you can't activate billing records before they're inserted.

---

### Phase 1: Foundation (Steps 1–3)

**What happens:** The build validates the local environment, assigns permission set licenses and groups, extends context definitions, cleans up settings incompatible with the target org type, and prepares decision tables and expression sets.

**Why it matters:** This is the scaffolding that everything else depends on. Permission set licenses (PSLs) unlock Salesforce features at the platform level — without the `RatingDesignTimePsl`, for instance, the org physically cannot store usage rating records. Permission set groups (PSGs) bundle the fine-grained permissions that users need to interact with RLM features.

**Key sub-flow: `prepare_core`** runs first and performs the heaviest lifting. Its step 0, `check_flag_rules`, stops the build if its feature flags contradict each other. On scratch orgs only (`when: org_config.scratch`), its steps 1-2 come first: `fix_scratch_org_identity` repairs the local `isScratch` flag the SF CLI can leave false on Enterprise Edition scratch orgs (so scratch-only commands such as `sf org create user` work later), and `set_scratch_org_password` sets a permanent admin password so Robot frontdoor logins aren't redirected to Change Your Password.

1. **Environment validation** (`validate_setup`, `prepare_core` step 3) — Confirms that Python, CCI, sf CLI, SFDMU v5, and Node.js are all installed and at compatible versions. This catches common "it works on my machine" problems before the build even starts.

2. **Permission set license assignment** — Assigns 30+ PSLs covering core RLM, billing, rating, AI, CLM, and other capabilities. These are assigned in waves because some licenses depend on others being present first.

3. **Settings cleanup** — Removes metadata settings that can cause deployment failures on certain org types. This currently runs for all org types, not just scratch orgs.

4. **Decision table scaffolding** — Check-only deploys the repo's decision tables that are Active in the org (`deactivate_changed_decision_tables`), deactivates only those the platform refuses to edit in place (structural changes) and redeploys them straight away, which reactivates them (`prepare_core` step 6), then deploys the pre-deployment metadata bundles (settings, permission set groups, tax metadata, decision tables) in `deploy_pre` (step 7). This runs for all org types. The reason for the deactivate-and-redeploy pattern: the platform will not change an active decision table's structure in place.

5. **Context definition extension** — Extends up to 11 standard RLM context definitions with custom attributes via the Context Service API. Two always run (Sales Transaction, Product Discovery) plus Asset, and a last always-on step adds the contract pricing attribute to the Sales Transaction Context (`apply_context_contract_pricing`); the remaining 8 are conditional: Cart (`commerce`), Billing and Collection Plan Segment (`billing`), Fulfillment Asset (`dro`), Contracts and Contracts Extraction (`clm`), Rate Management and Rating Discovery (`rating`). With `clm` on, the flow's first step (`enable_clm_context_service`, a Robot step) turns on **Context Service for Salesforce Contracts** in Setup (Contract Lifecycle Management > General Settings), because the Contracts extension's base, `ContractsContextDefinition__stdctx`, exists only while that setting is on. Metadata API cannot set it. It needs Salesforce Contracts and Context Definitions on, which `deploy_pre` (step 7) has already deployed. From then on, contracts created from opportunities, quotes and orders use Context Service instead of field mapping. The setting adds six Contract creation use-case mappings (Setup > Context Use Case Mapping) that point at the standard definition, not at `RLM_ContractsContext`. With `clm` off, the setting stays off. Contexts are how Revenue Cloud maps business processes to data — the Sales Transaction Context maps quotes, the Billing Context maps billing schedules, and so on. Each context needs custom extensions to support the demo data model.

6. **Rule library creation** (`breconfig` flag) — Creates pricing rule libraries and, when `dro` is also enabled, the DRO rule library. Skipped in default builds where `breconfig: false`.

7. **Change Data Capture for Quote and Order** (`enable_change_data_capture`, `prepare_core` step 17) — In 264 this is the only setup Help lists for the Sales Transaction Line Editor and the Transaction Summary to refresh on their own (a measured sales rep also needed View All on Quote; read section 6 of `skills/transaction-line-editor/references/stle-measured-behaviour.md` before granting it) when a flow, an Apex trigger or an Agentforce action changes the open quote or order. Only the user who caused the change sees the auto-refresh. To pick up other changes, such as another user's edit, select Refresh from the line editor's dropdown menu. Child objects don't need CDC. The task adds only the entities that aren't already selected. If the org's CDC allocation is used up (five entities without the CDC add-on), it logs a warning and the build continues without auto-refresh.

**`prepare_decision_tables`** (Step 2) activates a specific set of decision tables (`RLM_ProductCategoryQualification`, `RLM_ProductQualification` and `RLM_CostBookEntries`) on every org type. Decision tables are the lookup structures that drive pricing calculations, rate resolution, and tax computation.

**`prepare_expression_sets`** (Step 3) deactivates existing expression sets, validates that pricing schedule prerequisites are in place, and deploys expression sets in draft state across org types. Expression sets are the business logic rules that Revenue Cloud evaluates during transactions — they're deployed as drafts now and activated later (in Step 19) after all dependent data is in place.

---

### Phase 2: Metadata Deployment (Steps 4–7)

**What happens:** The core Salesforce metadata is deployed, payments infrastructure is set up, price adjustment schedules are activated, and the QuantumBit-specific metadata and permissions are applied. (Scratch org seed data is inserted later, in Phase 7's `prepare_scratch`.)

**Why it matters:** Metadata deployment is what gives the org its *shape* — the custom objects, fields, page layouts, flows, and settings that define how Revenue Cloud operates. Without this metadata, there's nowhere to put the data that comes in later phases.

**Payments** (Step 4, `prepare_payments`, conditional on `payments` flag) — Creates the Experience Cloud site that serves as the payments webhook endpoint, then deploys the site metadata and settings and publishes the Experience Cloud community. The webhook site must be created early because it takes time to provision and later steps depend on it. The site metadata in the repository uses a placeholder username to avoid storing real usernames in source control — right before deployment that placeholder is swapped for the org's actual username, and immediately after deployment it's restored. Nothing sensitive ever gets committed. If `payments` is off, every task inside this step is simply skipped.

**`deploy_full`** (Step 5) — This is the single largest step in the build. It deploys the core SFDX package from `force-app/main/default`. The `unpackaged/pre/` bundle is deployed earlier (before this step), and `unpackaged/post_*/` bundles (payments, billing portal, PRM, TSO, etc.) are deployed in their respective sub-flows later in the sequence. This single step pushes hundreds of metadata components to the org.

**Price adjustment schedule activation** (Step 6) — Activates two of the platform-seeded price adjustment schedules that group discount and markup adjustments, "Standard Attribute Based Adjustment" and "Standard Bundle Based Adjustment". It leaves the other three alone: "Standard Tier Based Adjustment" and "Standard Volume Based Adjustment", because no pricing procedure reads them, and "Standard Price Adjustment Tier". That last one stays inactive on purpose (the pricing data load at step 9 also sets it inactive): the platform refuses to add or remove volume tiers while that schedule is active, and a pricing load inserts any missing tiers. So a finished build shows "Standard Price Adjustment Tier" as Inactive, and its tiers still apply.

**QuantumBit preparation** (Step 7) — This step always runs, but if `quantumbit` is off the QuantumBit brand tasks inside are skipped, the Badger brand (step 20, with `badger` on) or plain placeholder logos (step 18, with `badger` off too) deploy instead ([Lightning themes](lightning-themes.md#brand-images-with-neutral-names)), and the build support bundle, the tools, the approvals, the mock integrations (all below), the Data Pipelines setting (with `analytics` on) and the `RLM_QuantumBit` permission set still run: that set ships in `force-app` and gives the running user the fields `force-app` adds to quotes and orders. When enabled, it deploys QuantumBit-specific metadata (UI themes, brand images, the demo setup guide page) and, with `calmdelete` also on (the default), assigns the CALM (Customer Asset Lifecycle Management) delete permission set. Two separate flags control QuantumBit content: `quantumbit` controls this metadata deployment, while the actual product and pricing data loads later in the flow are controlled independently by the `qb` flag.

**Build support and tools** (Step 7, `prepare_utils`) — Runs first in `prepare_quantumbit`. `deploy_post_build_support` runs on every build, whatever the flags, and deploys what the build itself uses: the `RLM_Build_Info__mdt` type the build stamp writes, the `RLM_DecisionTableManagerController` class the readiness wait reads, and the bulk decision table refresh flow. `deploy_post_utils` then deploys the optional demo and admin tools when `utils` is on (the default): account reset, usage upload and tables, the decision table, expression set and search index tools on the Home page, quick quote, the renewal actions and quote-to-opportunity sync. Step 5 of `prepare_quantumbit` assigns the tools' permission sets under the same flag. With `utils` off, activating an order no longer syncs its quote to the opportunity or closes a renewal opportunity, and step 26 leaves the contract and asset flows in Revenue Settings as the org has them. See [the tools' README](../../unpackaged/post_utils/README.md).

**Approvals** (Step 7, `prepare_approvals`, `approvals` flag) — Deploys `unpackaged/post_approvals` (the approval fields, flows, **Submit for Approval** action and permission sets), creates the approval email templates and assigns `RLM_Approvals` to the running user. The alert definitions that link the templates to the approval steps load with `qb` or `mfg`. On a tso build the running user also gets `RLM_ApprovalStatusEdit`. It does not need `quantumbit`. With `approvals` off, no page, permission set or site page names an approval field or flow of this bundle.

**Asset lifecycle actions** (Step 7, `asset_lifecycle_actions` flag, off by default; needs `quantumbit` and `utils`) — Deploys `unpackaged/post_asset_lifecycle_actions` at the end of `prepare_quantumbit` and assigns its permission set: **Amend Assets** on the Opportunity page (Initiate Amendment linked to that opportunity), **Add Filtered Assets** on the Quote page (adds the account's root lifecycle assets that still have quantity and aren't on the quote yet), and a **Renewal Quantity** field on Asset that an after-save Quote flow applies to a renewal quote's lines once it is priced. Step 31 places the actions on those pages, Renewal Quantity on the Asset page and the quote's Renewal Quantity Applied flag on the Quote page. See the bundle's README.

**Badger brand** (Step 7, `badger` flag, off by default; needs `quantumbit` off) — `deploy_post_badger`, step 20 of `prepare_quantumbit`, deploys `unpackaged/post_badger`: the Badger theme, its logos and the setting that makes the theme active. One of three bundles ships the two logo names that pages and the app use: `post_quantumbit` with `quantumbit` on, `post_badger` with `badger` on, or the grey `post_brand_placeholders` with both off. The first one deployed to an org stays, so `check_flag_rules` stops a build with both brands on. See [Lightning themes](lightning-themes.md#brand-images-with-neutral-names).

**Mock integrations** (Step 7, `prepare_integrations`) — The credentials and DRO integration provider definitions that the tax and DRO data and Contracts AI use live in `unpackaged/post_integrations`, apart from the QuantumBit branding. `prepare_integrations` runs as step 15 of `prepare_quantumbit`: it deploys the bundle when any of `dro`, `tax`, `clm`, `tso` or `quantumbit` is on, then assigns `DRO_Integrations` to the running user when `dro` is on. A build with `quantumbit` off therefore still gets them.

**AWS account id for Contracts AI** (Step 7, `deploy_post_integrations`) — The bundle includes `SalesforceContractsExtCredentials`, the AWS Signature V4 external credential Help's Contracts AI setup uses, and its AWS Account Id belongs to whoever owns the AWS account. The repo therefore holds the placeholder `aws-account-id-placeholder` there, and `deploy_post_integrations` decides what the org gets when it builds the deploy package. Set it with the `RLM_AWS_ACCOUNT_ID` environment variable. The `aws_account_id` task option also works and takes precedence, but CumulusCI writes the whole command line, `-o` values included, to `~/.cumulusci/logs/cci.log`, so prefer the variable. The value must be 12 digits. With neither set, the credential deploys without an AWS Account Id. That is the default, and the build works the same without an AWS account. The repo file is never modified, so nothing has to be reverted after a failed deploy. Each redeploy replaces whatever was set in Setup, so set the value at deploy time and not only by hand:

```bash
export RLM_AWS_ACCOUNT_ID=<your-12-digit-account-id>   # e.g. in your shell profile, never in the repo
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
```

The variable reaches the build the same way through a bare `cci flow run prepare_rlm_org --org <alias>`.

Under Docker, `./docker/rlm` and `docker/compose.yaml` forward `RLM_AWS_ACCOUNT_ID` from your shell when it is set, so export it before starting the container (for `./docker/rlm up`, before `up`; a running container keeps the environment it started with). The dev container reads it from the editor's own environment instead (`remoteEnv` in `.devcontainer/devcontainer.json`). An editor started from the Dock or a launcher does not see variables from your shell profile, so start the editor from a shell where the variable is exported (for example `code .` or `cursor .`), then rebuild or reopen the container.

If you did use `-o aws_account_id`, remember that `cci error gist` uploads `cci.log` to a GitHub gist, and that log starts with the command line, `-o` values included.

Never commit the value. If the file holds anything other than the placeholder (for example after a retrieve from an org), `deploy_post_integrations` fails, and so does the offline gate (`tests/test_external_credentials.py`).

---

### Phase 3: Product Catalog and Pricing (Steps 8–9)

**What happens:** The product catalog master (PCM) data is loaded, with each product's image URL, and pricing data (price books, adjustments, tiers) is inserted.

**Why it matters:** Products and pricing are the foundation of every Revenue Cloud transaction. A quote can't be created without products to sell, and those products can't be priced without price book entries and adjustment rules.

**Product data loading** (Step 8) — For the QuantumBit data shape, this loads a plan of 28 objects (26 loaded, 2 marked `excluded`) including Product2, ProductCategory, ProductCatalog, ProductSellingModel, ProductSellingModelOption, and their relationships. The PCM data defines the full product hierarchy — what products exist, how they're categorized, what selling models they use (one-time, subscription, usage-based), and how they relate to each other as bundles and components. Each product's image URL (`DisplayUrl`) is carried in the same plan's `Product2.csv`; there is no separate image pass. The images it names deploy first, from `unpackaged/post_qb_images` (`deploy_post_qb_images`, `qb` flag) and `force-app`, whatever `quantumbit` says.

**Pricing data loading** (Step 9) — Loads pricing objects including PricebookEntry, PriceAdjustmentSchedule, PriceAdjustmentTier, and their relationships (the plan has 13 write operations and 3 read-only prerequisite lookups). Every object matches existing rows on its key (upsert), so a reload into a built org adds no duplicates and deletes nothing; `delete_quantumbit_pricing_data` remains for a manual full teardown. With `index_and_search` on, the step ends by starting the first search index (`start_first_search_index`), which step 27 needs.

---

### Phase 4: Business Process Configuration (Steps 10–17)

**What happens:** Each major Revenue Cloud capability gets its data loaded and activated — document generation, dynamic revenue orchestration, tax, billing, collections, analytics, CLM, and usage rating.

**Why it matters:** This is where the org goes from having a product catalog to being able to actually *do things* with it — generate quotes with documents, calculate taxes, create billing schedules, rate usage, and orchestrate fulfillment.

**Document Generation** (Step 10, `docgen` flag) — Creates the DocGen template library, enables the Document Builder toggle via Robot Framework (this is one of those settings with no API), deploys document templates and seller fields, and activates templates. DocGen allows users to generate PDF quotes and contracts directly from Salesforce.

**Dynamic Revenue Orchestration** (Step 11, `dro` flag) — Loads fulfillment plan data that defines how orders are decomposed and routed for fulfillment. DRO data includes dynamic user assignment — the build queries the target org for the running user and injects that user's Name into the data, because fulfillment assignments are user-specific.

When an order is activated, `RLM_Submit_Order_on_Activation` submits it to fulfillment and then asks for its assets. If the asset request fails, the order stays submitted, fulfillment asks for the assets again when its plan completes, and the flow writes a row in the order's **Revenue Transaction Error Logs** list (Related tab). The row belongs to the order's owner, because on a default build the sales representative can't activate orders, so someone else always does; administrators and fulfillment admins and designers see it too, other colleagues, billing staff included, do not. It can outlive the problem: if the order's assets exist, the row is out of date. If the platform refuses the row, the order is still submitted, but nothing on it says that the request failed [Measured: 2026-12-27, 264, default scratch build]. Large deals with `large_stx` on work differently: see "Large deals with and without the `LargeTransactionPilot` feature" in [Phase 7](#phase-7-final-configuration--personalization-steps-2632).

**Tax** (Step 12, `tax` flag) — Creates the tax engine instance, loads tax policies and treatments, and activates tax records. The tax engine is a Revenue Cloud component that calculates tax at transaction time. It must be created via Apex before tax policy data can reference it. Estimated tax on quotes and orders ("Add Estimated Taxes to Quotes and Orders") is **off** by default. With it on, a Sales Price Amendment that lowers the price fails with "TaxAmount can't have a negative value"; with it off, quotes finish pricing at `CompletedWithPricing` rather than `CompletedWithTax`.

To turn it on, set `quote_est_tax: true` together with `tax: true`. Help requires a tax engine and a tax policy first, so `prepare_core` step 18 deploys it off and `prepare_tax` step 6 turns it on after the engine, the tax data and activation. The tax policies come from the QuantumBit or the manufacturing tax data (`qb` or `mfg`, not on a `refresh` re-run, which reuses the existing ones). Without an active policy, step 6 deploys the setting off and logs a warning. `deploy_post_prm` then also grants partners read access to the new Quote and QuoteLineItem tax fields. Nothing needs editing by hand, and the setting isn't in `unpackaged/pre`, so re-running `deploy_pre` leaves it alone. With `tax: false` the setting stays off; `prepare_core` step 18 logs a warning saying so when `quote_est_tax` is on.

**Billing** (Step 13, `billing` flag) — The most complex data load in the build. Billing data is loaded in four passes because of circular dependencies between billing objects — for example, billing treatments reference legal entities, but legal entity assignments reference billing treatments. After data loading, the build activates billing flows, sets the default payment term, checks that every billing treatment has a billing policy (`validate_billing_structure`, step 9, with `qb` or `mfg`, not on `refresh`; it stops the build and names those without one), activates billing records, and deploys billing-specific settings including ID resolution settings (which tell the billing engine how to resolve record references) and invoice template settings. Billing Settings' Credit, Payment, and Refund Application is set to **Line Level** (`post_billing`, `enableTransactionsApplicationToInvoices` false), so credit memo and payment lines apply to invoice lines. Changing it on an org that already has invoices causes tax summary differences. Re-running `prepare_billing` on an existing org switches it to Line Level; its earlier header-level applications stay as they are. Turning on invoice email delivery through the Metadata API doesn't create the Default Invoice Email Template (only the Setup toggle creates it), so `prepare_billing` step 14 (`create_default_invoice_email_template`) creates it and step 15 (`deploy_billing_email_template_settings`) selects it. Other `prepare_billing` steps: `create_sequence_policies` (step 5 with `qb`, step 6 with `mfg`, Connect API; not on `refresh`), `activate_ledger_rule_filters` (step 19, with `qb` or `mfg`, gives the filtered ledger rules their filter rows and activates them, so US invoice and credit memo lines split between deferred and earned revenue; run it again after any reload of the billing data; re-running `prepare_billing` on an existing org also sets three older ledger rules Inactive where they would post lines twice or to the wrong account, see [the filtered rules](../../skills/billing-payments/references/accounting.md#the-filtered-rules)), `recalculate_billing_psg_after_settings` (step 20, so the `RLM_RCB` permission set group includes the fields the billing settings add), `create_invoice_schedulers` (step 21, inactive sample schedulers; not on `refresh`), `seed_billing_arrangement_sample` (step 22, split-billing and invoice-grouping samples; needs `qb`, `tax` and `sample_data`, not on `refresh`), and the `prepare_billing_portal` subflow (step 23, a no-op unless `billing_portal` is also on).

**Collections** (Step 14, `collections` flag) — Stands up Revenue Cloud Billing collections (collection plans, promises to pay, dunning); this is not the separate Collections and Recovery product (see the `collections` skill). The step disables any already-active case decision matrix (idempotency), deploys the `unpackaged/post_collections` bundle (`RLM_Create_Promise_to_Pay` and the other collection flows, collection quick actions, timelines and supporting metadata, including the "Bad Debt" Credit Memo Reason Code that `RLM_WriteOffInvoices` sends), seeds and activates the `DetermineCaseReasonAndRelatedAttributes` decision matrix, then deploys the case-creation flow `RLM_Create_Case_for_Collection` from `unpackaged/post_collections_case_flow` (it can only validate once the matrix version is active), and assigns the `RLM_CollectionsUI` permission set. The Collections flexipages, list views and two apps — `standard__CollectionConsole` (an override of the standard Collection Console app, whose navigation includes the standard Collections Specialist Console tab) and `RLM_Receivables_Management` (open to administrators only) — are assembled later by the UX layer (Step 31), gated on the same flag; the native `CollectionsAndRecoveryPsl` is assigned earlier in `prepare_core`. On by default (`collections: true`) — disable with `collections: false`.

**Analytics** (Step 15, `analytics` flag) — Enables full CRM Analytics via browser automation (Robot/Selenium). In Release 262 (Summer '26), the legacy `InsightsSetupSettings` VF iframe approach was removed; the build now clicks "Enable CRM Analytics" on the Analytics Getting Started page (`/lightning/setup/InsightsSetupGettingStarted/home`). The step is idempotent — if CRM Analytics is already enabled, the page offers Launch CRM Analytics instead and the task skips the click. The same flag turns on Data Pipelines (the `sonicEnabled` setting) earlier, in step 7: `deploy_post_analytics_settings`, step 19 of `prepare_quantumbit`, for every brand. Without it the org refuses the usage summary jobs with `USER_ERROR_ACCESS_MISSING`, even for the build's admin user [Measured: 2026-12-25, 264, Badger brand scratch org]. With `analytics: false` the build turns on neither Data Pipelines nor CRM Analytics. The build user still gets the CRM Analytics Plus license (`prepare_core`), because the core permission set groups for billing and revenue intelligence need it.

**CLM** (Step 16, `clm` + `clm_data` flags) — Loads Contract Lifecycle Management reference data from the `qb-clm` plan (clause category configuration and the contract lifecycle's object-state definitions: values, transitions, action definitions and transition actions); `insert_clm_clause_sets` then inserts the document clause sets. The platform creates the `Legal` object-state definition inactive, so one run leaves it inactive; rerun `prepare_clm` (or `insert_clm_data`) to activate it. Clause sets always load as Draft (`Status` is not writable). For a non-scratch org outside the build, the `load_clm_data_prod` flow runs `insert_clm_data_prod` and then `insert_clm_clause_sets`.

**Rating** (Step 17, `rating` and `rates` flags) — Loads usage rating design-time data when `rating` is enabled. Rate card loading and the final activation steps additionally require `rates` to be on. Rating data is loaded by two plans: `qb-rating` (units of measure, usage resources, PURs) and then `qb-rating-entitlements` (the policies `ProductUsageResourcePolicy`, PURPs, and the grants `ProductUsageGrant`, PUGs). There are two because on SFDMU 5.8.0 a child can't match on its parent's two-level traversal key, so the loader looks up the PUR Ids on the org first, and the PURs must already exist. With `q3` on too, `q3-rating` and `q3-rating-entitlements` load next. Rate card data is loaded separately when `rates` is also enabled. Rating and rate card loads match existing rows and delete nothing, so a rerun reloads a built org in place. Activation happens in two separate steps. First, a 7-step Apex script activates UnitOfMeasureClass, UsageResource, PURs and PUGs in the platform-required order (PURPs are not activated). Its step 2.5 is a safety net for duplicate Draft PURs, which the current plans do not create (hand-made copies, older plan revisions): 2.5a deletes each duplicate's Draft PUGs and all its PURPs, 2.5b then deletes each duplicate left with no children (an Active PUG keeps it, and the script warns). Then rate card entries are activated via the Salesforce REST Composite API — in Release 262, `RateCardEntry` DML via the SOAP/Apex Execute Anonymous path raises an `UNKNOWN_EXCEPTION` platform regression; the REST path works correctly.

---

### Phase 5: Expression Sets and Permissions (Steps 18–23)

**What happens:** The approval fields are added to the sales transaction context, expression sets are re-deployed from draft to active state with the quote-line approval steps in the default pricing procedure, TSO-specific permissions are applied, procedure plans are created, PRM community is published, and Agentforce agents are deployed.

**Why it matters:** Expression sets are the business logic engine of Revenue Cloud — they evaluate pricing rules, validation rules, and product qualification rules at transaction time. They were deployed as drafts in Phase 1 because they reference data that didn't exist yet. Now that all data is loaded, they can be activated.

**Approval context** (Step 18, `approvals` flag) — Extends the Sales Transaction Context with the approval fields on quote lines and order products. It runs before step 19 because the approval steps write to these tags.

**Expression set activation** (Step 19) — Re-deploys expression sets with active status using XPath transformation of the metadata XML. This is a deliberate two-pass approach: deploy as draft first to avoid validation errors against missing data, then activate once all data is in place. After the deploy, the task reads back the deployed versions and by default fails the build if one is missing, has a different VersionNumber, is inactive, or is not the version that executes. The step cannot be re-run or harness-resumed on a built org (the platform refuses to redeploy an active version), so continue with the remaining steps; on a future build, `-o activate_and_deploy_expression_sets__version_check warn` downgrades the check to a warning. See the expression-sets skill → [Multi-version orgs](../../skills/expression-sets/SKILL.md#multi-version-orgs).

**Approval flags** (part of step 19, `approvals` flag) — With `approvals` on, the package that step 19 deploys has the `approval_flags` overlay merged into `RLM_DefaultPricingProcedure`, so the procedure is activated once, with its approval steps. The read-back also compares every step and variable the org stored for that version with the package. If it reports missing approval steps, run `prepare_approvals_pricing` before the remaining steps: no later step adds them, and without them no discount level is set. On every reprice the procedure resets each line to level 0 with a blank label, then bands the line discount: 15% to under 25% is Manager (level 1), 25% to under 35% is Director (level 2), and 35% to under 100% is VP (level 3). It writes `RLM_Approval_Level_Calc__c` and `RLM_Approval__c` on the line, and `Quote.RLM_Approval_Level__c` rolls up the highest line level. To add the same steps to an org that is already built, turn the flag on and run `prepare_approvals` (the fields), then `prepare_approvals_pricing`; the latter is not part of `prepare_rlm_org`. The approval logic lives in `RLM_DefaultPricingProcedure` itself, not in the approval fields, so the flags are set by any reprice that runs that procedure — directly or as the `DefaultPricing` section of a procedure plan. A procedure that replaces it would need the same steps.

**TSO preparation** (Step 20, `tso` flag) — Assigns the Copilot permission set groups and the orchestration process manager permission set, and deploys the metadata bundle specific to Trialforce Source Orgs. Its last step runs on every build and assigns `ERIBasic` and `EventMonitoringPermSet` when the org has them. TSOs have a superset of permissions because they're used to generate trial orgs that need to work out of the box.

**Procedure plans** (Step 21, `procedureplans` flag) — Creates Procedure Plan Definitions and their associated sections and options via the Connect REST API and SFDMU data loading. Procedure plans define the step-by-step flows for quote pricing and other revenue processes. The plan is built **inactive** unless `procedureplans_active` is true (default false), so quotes are priced by the Revenue Settings default procedure alone. With a plan active, the price waterfall shows only the last procedure in the plan (Help: *Pricing Procedure Plan Limits*), and the default procedure runs again after the plan, which applies price revision (CPI uplift) twice. PRM distributor pricing (`RLM_PRM_DISTI_Pricing_Procedure`) runs only through the plan, so it's off by default too.

**PRM** (Step 22, `prm` flag) — Creates the Partner Central community, publishes it, and extends the Sales Transaction Context with partner account attributes — all of which happen whenever `prm` is on. Loading the QuantumBit PRM product data additionally requires `qb`; with `qb` off, the community is still created and published but that data load is skipped. Two sub-steps run only with both `tso` and `prm_exp_bundle` on (both are off by default): deploying the full Experience Bundle and assigning the `RLM_PRM` permission set.

**Agentforce agents** (Step 23, `agents` flag) — Deploys the Agentforce agents and their settings, classes and flows, publishes and activates them (except `RLM_Quoting_Assistant` and `RLM_Revenue_Quote_Management`, which are excluded for now), and assigns six permission sets: one for each of the four agents, and the two agent access sets.

---

### Phase 6: Constraints and Guided Selling (Steps 24–25)

**What happens:** The Constraint Model Library (CML) is imported, constraint settings are configured via Robot Framework, and guided selling metadata is deployed with Product2 guided-selling values loaded.

**Why it matters:** Constraints define the product configuration rules — what products can be combined, what options are required, what configurations are invalid. These are critical for CPQ (Configure, Price, Quote) workflows where users build complex product bundles.

**Constraints** (Step 24, `constraints` and `constraints_data` flags) — This is a multi-step process with two independent flags. The `constraints` flag gates: deploying constraint metadata (classes, triggers, UI components), and applying the context constraint engine node status. The transaction processing types load when either flag is on, because the settings step picks one. The `constraints_data` flag independently gates: configuring constraint settings via Robot Framework (a UI-only toggle), validating the CML data structure, importing the constraint model datasets (Server2 and QuantumBitBundle, which also require `qb`; RLM_MFG_GeneratorSet and RLM_MFG_Fuel_Cell, which also require `mfg`) with polymorphic ID resolution, and activating their expression set versions (see `datasets/constraints/README.md`). The flow does not require `constraints` to be set before `constraints_data` steps run — they are independently gated — but in practice both are enabled together for a fully functional constraints setup. The CML import is particularly sophisticated — it resolves polymorphic IDs across Product2, ProductClassification, and ProductRelatedComponent records using Salesforce ID prefix detection.

**Guided Selling** (Step 25, `guidedselling` flag) — Assigns guided selling permission sets, deploys guided selling metadata, and loads Product2 guided-selling field values via the `qb-guidedselling-products` plan (with `qb`). `prepare_guidedselling` also runs `configure_search_index` (its step 5, gated only on `guidedselling`). Guided selling creates interactive discovery flows that recommend products based on customer responses. Its last step deploys the access that sellers need, [`unpackaged/post_guidedselling_access`](../../unpackaged/post_guidedselling/README.md#access-for-sellers), which `prepare_personas` then gives to the sales rep. Its steps 6 to 9, on the `mfg_guidedselling` flag (off by default; needs `guidedselling`, `mfg` and `index_and_search`), do the same for manufacturing: deploy [`unpackaged/post_manufacturing_guidedselling`](../../unpackaged/post_manufacturing_guidedselling/README.md), assign its permission set, load `mfg-guidedselling-products` and add its fields to the index. Guided selling reads these product fields only with product search on, which is why the flag check stops a build with `mfg_guidedselling` and without `index_and_search`. QuantumBit's guided selling also finds no product with `index_and_search` off, as in a default build; no rule stops that.

---

### Phase 7: Final Configuration & Personalization (Steps 26–32)

**What happens:** Revenue settings are configured via Robot Framework, pricing discovery is reconfigured, the Product Catalog search index build is started, the optional feature extensions (Large Sales Transaction, Personas, Manufacturing) and the UX layer are deployed, and scratch org seed data is inserted.

**Why it matters:** This phase is the "polish and personalize" pass — it wires together the pieces assembled in previous phases, layers on optional feature extensions, and assembles the user-facing UX so the org is demo-ready.

**Revenue settings configuration** (Step 26) — Uses Robot Framework to navigate the Revenue Cloud Setup UI and configure settings including the pricing procedure, usage rating toggle, instant pricing toggle, and create orders flow; `prepare_revenue_settings` step 3 (`configure_core_pricing_setup`, a separate Robot run) sets the default pricing procedure on the Pricing Setup page. These are among the last settings configured because they reference components deployed and activated in earlier phases.

**Pricing discovery reconfiguration** (Step 27) — Reconfigures pricing discovery by updating expression-set driven pricing setup and (when `qb` or `mfg` is enabled) product discovery settings. This ensures pricing discovery stays aligned with the metadata and data loaded earlier in the build.

**Product search** (Step 27, `index_and_search` flag, off by default; needs `qb` or `mfg`) — Waits until the index that step 9 started is active (`wait_for_search_index`, normally at once), because the org refuses Index and Search without one. Then turns on Index and Search and Partial Search in Setup and makes Product Code and SKU searchable, so the index rebuild that follows covers them and a partial code or SKU finds products (the Guided Selling step's `configure_search_index` is separate and runs whenever `guidedselling` is on). It is opt-in because Product Discovery then reads the index: until the index is rebuilt again (`rebuild_search_index`), a product loaded later doesn't appear and an edited one is found only by its old values, and the List Products API sorts only by Name and filters only with `eq` and `in`. Turning Index and Search back off in Setup may not stick. All of this also applies to a build with `mfg_guidedselling`, which needs this flag, and QuantumBit's guided selling starts to find products. Details: `datasets/search_index/README.md`.

**Search index rebuild** (Step 27, `rebuild_search_index`, the last step of `prepare_pricing_discovery`) — Initiates a FULL, IMMEDIATE Product Catalog (PCM) search index build via the Connect API (`connect/pcm/index/deploy`), so the catalog loaded during the build is searchable for product browse and guided selling. It starts here, after the last step that loads products or changes what is indexed, so that it runs while steps 28 to 33 do. This is the same operation the **Build Catalog Index** component performs from the UI. The build runs asynchronously on the platform (allow several minutes); the task initiates it, logs the snapshot id and saves the server time of the request in the CCI org config, so step 38 counts only builds finished after it. A failed index call fails the step, because step 38 waits for this build; rerunning the step retries it. Set `raise_on_failure: false` to warn and continue instead (the index can be rebuilt later via the component). To confirm a build completed in this org — after a build, or on a Trialforce-spun org — run `cci task run check_search_index_readiness --org <cci_alias>`, or `cci flow run check_org_readiness --org <cci_alias>` for the decision tables too.

**Large Sales Transaction** (Step 28, `large_stx` flag) — Deploys the `unpackaged/post_large_stx` bundle (the large-deal reprice / preprocess / setup-quote Apex, LWC, and supporting metadata) and assigns the `RLM_LargeSalesTransaction` permission set to the running user. When `billing` is also on, `seed_large_deal_billing_treatment` (`prepare_large_stx` step 4) seeds the Exclude-from-Billing policy and treatment that Prepare for Activation writes onto large-deal order items that have none; the treatment does not stay on them (see below). When `qb` is also on, `seed_large_stx_favorites` (`prepare_large_stx` step 5) writes the Set Up Quote Favorite recipes from `config/large_stx_favorites.json`, resolved to the org's own price book entries; a product the org lacks stops it with its name. With the default pricing procedure a Favorite on a Large Deal quote saves no lines and holds the quote for 30 minutes (see the paragraph below and the `transaction-line-editor` skill's runtime behaviour reference). Before that bundle, it deploys `unpackaged/post_large_stx_settings` on its own, which turns on Large Transaction Processing (`RevenueManagementSettings.enableLargeTransaction`). Scratch orgs are created with it off: every scratch definition sets `enableLargeTransaction: false`. `unpackaged/pre/1_settings` deliberately leaves it out, so re-running the build on a large-deal org keeps it on. The separate deploy is needed because, while the setting is off, `Quote`/`Order.IsLargeDeal` is read-only and `Order.PreprocessingStatus` doesn't exist, so the bundle's Apex wouldn't compile in the same deploy. Off by default — enable for large-deal demo scenarios.

**Large deals with and without the `LargeTransactionPilot` feature** — `large_stx` needs no scratch feature to build. In two builds of the default Enterprise shape (with `"release": "previous"` added to get 264), identical except for that feature, it made no difference to which steps worked for a large deal of 10 lines at quantity 1. Larger deals and other quantities were not tried. A pilot scratch feature can be limited to some Dev Hubs, so yours may not be able to create an org with it. The two orgs also looked the same: their object lists, standard objects' fields, standard actions, permission sets and licenses, limits and Settings metadata differed only in record ids, usernames and org names. Anything below that another Measured tag does not cover was seen on both builds [Measured: 2026-12-24, 264, two scratch builds, with and without LargeTransactionPilot, 10 lines at quantity 1]:

- **Works:**
  - the settings deploy, which turns `enableLargeTransaction` on;
  - the Set Up Quote wizard's large-deal path, run through its Apex entry point instead of the screen: it creates an empty large quote, then adds the lines. The lines are saved only when pricing succeeds (see **Fails**). One quote on the build without the feature was never created, with an Apex error at the first step ("No such column 'Name' on sobject of type Case"), cause not known;
  - **large-deal pricing with a ListPrice-only procedure** (a pricing setting and a List Price element). It priced 5 of 5 large quotes without the feature and 3 of 5 with it; the two failures reported "Something went wrong while enqueueing the next step", not a pricing refusal, and left the quote with no lines. An earlier build without the feature failed with such a procedure [Measured: 2026-11-28, 264, one scratch build]; why the two differ is not known;
  - Create Orders from Quote from a priced large quote, then the order's reprice, preprocessing (`PreprocessingStatus` `CCCC`), activation and assets. Preprocessing needs a procedure that also fills `NetUnitPrice` and `TotalLineAmount`: with ListPrice alone, it reported both as missing on every line [Measured: 2026-12-24, 264, one scratch build with the feature, 10 lines at quantity 1].
- **Fails:**
  - **Large-deal pricing with the shipped default procedure.** The quote ends as `PriceCalculationFailed` with no lines, so the lines added in the wizard are lost. To take a large deal to activation, build your own procedure and choose it in Revenue Settings (`configure_revenue_settings` with its `pricing_procedure` option). The one that worked had a pricing setting, a List Price element, and assignments that copy the list price into `NetUnitPrice` and `TotalLineAmount`; as a line total, that is right only at quantity 1. It leaves out the shipped procedure's other pricing steps, and the choice applies to standard quotes too, so use it only where list price is enough. Running step 26 again sets the shipped procedure back.
    - Tried and refused: the shipped default, with `SF-Pricing-00010`, "This pricing procedure contains incompatible elements. Remove these elements: BreakdownLineMapping and try again." (`BreakdownLineMapping` is the Map Line Item element), and a copy without that element, with an error that gives no reason. Both price a standard quote. No other shipped procedure was tried.
    - While the large quote can't be priced, Create Orders from Quote rejects it. On an order made from a standard quote and marked as a large deal, Prepare for Activation can't enqueue preprocessing, because its reprice fails [Measured: 2026-11-28, 264, one scratch build without the feature].
  - **Billing a large order**: the platform refuses `createBillingSchedulesFromBillingTransaction` with "We can't process billing for such large transactions."
- **Billing does not start by itself for a large order.** The `large_stx` version of `RLM_Submit_Order_on_Activation` skips Submit Order for every large deal, because fulfillment is limited to 1,000 order items [Repo: unpackaged/post_large_stx/flows]. Billing not starting is a consequence, separate from the platform refusal above: the order's `OrchestrationSbmsStatus` stays blank, so the build's order-to-billing flow never runs, and the activated large orders had no billing schedules.
- **A failed asset request on a large order is an error record on the order, and activating the order again did not cure it** [Measured: 2026-12-27, 264, one scratch build from the default Enterprise shape, `enableLargeTransaction` on, without `LargeTransactionPilot`, two orders of one line each, marked as large deals]. A large order is not submitted, so nothing but the flow asks for its assets.
  - The platform queues the request (an `AssetizationAsyncJob` in `AsyncOperationTracker`) and the flow ends before it is done. An ordinary product got its asset within seconds.
  - With a product that wasn't assetizable, the job ended `CompletedWithFailures` and the order got a `RevenueTransactionErrorLog` row in the category `OrderToAsset`: "You can't convert the order products to assets because they have a No Change order action." There was no flow error, so nothing in `FlowInterview`. A request that is refused before it is queued would still be a flow error, because the step has no error path: with no asset and no log row, look in `FlowInterview` for `CurrentElement` `Assetize_Large_Order`, or `Assetize_Order` in an org that still has the older flow [inferred from the flow; not run with a large order].
  - If the product is meant not to become an asset, the error record is expected and nothing needs doing.
  - If it should become one: the platform did not try again in 19 minutes. After the product was corrected, activating the order again and calling `createOrUpdateAssetFromOrder` for it both failed with the same message. Changing the line cleared the preprocessing, which then asked for a reprice. The reprice was not tried, so whether an order that can be repriced (see **Fails** above) recovers that way is not known. The way we expect to work is to correct the product and make a new order [inferred: not run with the corrected product]. The first order stays activated, so decide what happens to it before you make another for the same deal. Whether an order whose request failed for another reason can be recovered was not tested.
- **The Exclude-from-Billing treatment does not stay on the lines.** Prepare for Activation writes it onto order items that have no treatment, but after preprocessing every line had the ordinary billing treatment. Two more results were seen only on the build without the feature: the reprice that the same action starts clears the treatment when it saves; and writing the treatment after pricing instead blocks the order, because the write sets the order's `ValidationResult` to `TransactionIncomplete`, preprocessing then fails with "The prices aren't currently up to date on this Order. Click Reprice All, and try again.", and activation is refused [Measured: 2026-12-24, 264, one scratch build without the feature, 10 lines at quantity 1].

**Personas** (Step 29, `personas` flag) — Deploys persona profiles, permission set groups, permission sets and one Apex test class (`RLM_BillingInvoiceDocumentsAccessTest`) from `unpackaged/post_personas`. The bundle used to have no Apex; a deploy that runs local tests (production) runs every local test in the org, this class included. It also sets organization-wide defaults for the Sales Rep persona (Account/Asset/Contract/Order → internal Read/Write), creates the Sales Rep scratch user, and assigns that user the persona PSG and sales-rep permission set (plus the permission sets of other features that are on, for example `RLM_DocGen` with `docgen`, `RLM_LargeSalesTransaction` with `large_stx`, and `RLM_PRM_QuoteCreation` with `prm` and `prm_pricing`). With `guidedselling` on, the user also gets what guided selling needs, an Omnistudio license seat among it; when the org has no free seat, that step logs a warning and the build goes on without it ([Access for sellers](../../unpackaged/post_guidedselling/README.md#access-for-sellers)). Runs before `prepare_ux` so persona profile templates are assembled in the same UX pass.

**Manufacturing core** (Step 30, `prepare_manufacturing`, `mfg_core` flag, off by default) — Deploys the manufacturing capability in this order: `unpackaged/post_manufacturing_settings` (turns on Manufacturing, Sales Agreements with Revenue Management, and Rebates; the Sales Agreement objects exist only after that [Measured: 2026-12-24, 264, ent-mfg scratch]), `unpackaged/post_manufacturing_core` (fields, Apex, the `RLM_MFG_RCA` permission set and the `RLM_MFG_scratch` permission set group), the group for the running user, then the flows and quick actions in `unpackaged/post_manufacturing/flows_and_actions`. The group has to come before the flows: without it the org refuses the two flows that write Sales Agreements (`You can't create SalesAgreement records in a flow.`) [Measured: 2026-12-24, 264, ent-mfg scratch]. It needs `constraints` on, because `RLM_MFG_RCA` grants two fields that `post_constraints` ships, and an org with the Manufacturing licenses: use the `ent-mfg` scratch shape, or the `ent-badger` profile of the [build harness](build-harness.md#profiles), which turns the Badger brand on too. The org also needs multiple currencies on: six of the flows name a currency field, which an org with one currency does not have. No build flag turns that on; the `ent-mfg` shape has it. Only the running user gets the group, because the scratch shape has one Rebate Management seat and two Sales Agreement seats [Measured: 2026-12-24, 264, ent-mfg scratch]. The [manufacturing parts of the pages](../features/dynamic-ux-assembly.md#manufacturing-parts-of-the-pages), the Sales Agreement page among them, come with the UX step (31), so they need `ux` on. With the `mfg` flag on too, the flow then applies the manufacturing context mappings (`datasets/context_plans/mfg`) and, with `dro`, loads the fulfillment data ([Manufacturing data](#manufacturing-data) below). One full build of `ent-badger`, then without that data, ran all its steps, and the build user could then create a sales agreement [Measured: 2026-12-24, 264, ent-mfg harness build]. Know two things before you turn it on:

- **It changes new contracts that have a source quote, with any brand.** The flow `RLM_MFG_Contracts_Add_Obligations` runs on every new contract that has a source quote. It gives the contract the quote's name, copies the billing and shipping address of the contract's own account, and adds five sample obligations, three of which name "Badger" as the party. Each address field is copied only where the account has a value; otherwise the contract keeps its own. An address typed on a new contract is therefore replaced wherever the account has one. It sets no term. For a contract made with a sales agreement, `RLM_MFG_RC_Create_Contract_From_Quote` ends each contract price with the agreement at the latest.
- **Without `mfg`, the covered asset on a service contract quote is not kept.** The action **Create Service Contract Quote** relies on the `CoveredAsset__c` attribute of `RLM_SalesTransactionContext`, which only the plan in `datasets/context_plans/mfg` adds, and only a build with `mfg` on applies it. In an org test without the plan the covered asset stayed blank on the quote's lines [Measured: 2026-12-24, 264, ent-mfg scratch]; that the missing attribute is the cause has not been confirmed.

**Manufacturing rebates** (Step 30, last in `prepare_manufacturing`, after account forecasting, `mfg_rebates` flag, off by default) — Deploys the rebate calculation job and the rebate field mappings (`unpackaged/post_manufacturing_rebates`), then loads one sample rebate program (`insert_mfg_rebates_data`) and compares it with the org. A job that is already on the org is left as it is, with a warning when it differs from the file: [replacing it](../../unpackaged/post_manufacturing_rebates/README.md#running-it-again) is a separate command. It needs `mfg_core`, and `analytics` for the job; `check_flag_rules` stops a build without either. A new build shows a program with no calculated rebates until you [add a test journal and run the job](../../unpackaged/post_manufacturing_rebates/README.md#calculate-rebates-for-the-sample-program). With `ux` on, step 31 puts the rebates card on the Quote page (Incentives tab) and the Sales Agreement page and adds the [Rebates app](../features/dynamic-ux-assembly.md#applications). The `ent-badger` profile of the [build harness](build-harness.md#profiles) turns the flag on.

<a id="manufacturing-data"></a>**Manufacturing data** (`mfg` flag, off by default) — Loads the "Badger Equipment" plans in `datasets/sfdmu/mfg`, alone (`qb` off) or beside the QuantumBit data, under any brand. It is not a step of its own. Products, prices, tax and billing load where qb's and q3's do, after them and before the records are activated. Fulfillment loads later, in step 30, after the flows it names:

| Step | What `mfg` adds |
|---|---|
| 7 | The approval alert definitions (`prepare_approvals`, with `approvals`), which would otherwise need `qb` |
| 8 | The product images (`deploy_post_mfg_images`), then products, bundles and catalogs (`insert_mfg_pcm_data`) |
| 9 | Currencies, prices, adjustments and costs (`insert_mfg_pricing_data`) |
| 12 | Tax policy and treatment (`insert_mfg_tax_data`, with `tax`; not on `refresh`) |
| 13 | Billing policies, treatments and ledger rules (`insert_mfg_billing_data`), two numbering policies (`create_sequence_policies`) and the ledger rule step, with `billing`; on `refresh` only the ledger rule step |
| 24 | The two constraint models, RLM_MFG_GeneratorSet and RLM_MFG_Fuel_Cell, validated, imported and activated after qb's (steps 11 to 15 of `prepare_constraints`), with `constraints_data` |
| 27 | The Default Catalog `Badger Equipment`, when `badger` is on or `qb` is off; product search, with `index_and_search` |
| 30 | The context mappings (`apply_context_mfg`), with `mfg_core`; fulfillment steps and decomposition rules (`insert_mfg_dro_data`), with `dro` |

With `dro` on it needs `mfg_core`, because two fulfillment steps name flows that ship there; `check_flag_rules` stops a build without it. There is no usage or rating data, and billing covers the US only. See the [plans' README](../../datasets/sfdmu/mfg/README.md). The `ent-badger` profile builds it without the qb data; for both sets, set `qb: true` as well. What to show on the finished org is in the [manufacturing demo runbooks](manufacturing-demo-runbooks.md). A new scratch org was built with both sets, and `q3`, on 264 (2026-12-25).

**Manufacturing document templates** (Step 30, in `prepare_manufacturing`, `mfg_docgen` flag, off by default) — Deploys `unpackaged/post_manufacturing_docgen` (a sales proposal for a quote, a price contract for a contract), checks the template files, and activates both templates. It needs `docgen` on, and no manufacturing flag or data: the documents print whatever the quote or contract holds, under the Badger logo. Keep `clm` on, its default: the price contract has the usage type `Contract_Lifecycle_Management` and was not tried with `clm` off, so the flag check warns. See the [bundle's README](../../unpackaged/post_manufacturing_docgen/README.md).

**Manufacturing forecasting** (Step 30, in `prepare_manufacturing`, `mfg_aaf` flag, off by default) — Deploys the Advanced Account Forecasting fields, permission set, dimension and forecast set from [`unpackaged/post_manufacturing_aaf`](../../unpackaged/post_manufacturing_aaf/README.md), assigns `RLM_MFG_AAF` to the running user, and loads one account forecast with 200 facts (`insert_mfg_aaf_data`). It needs `mfg` for the products and `mfg_core` for the setting and the access; `check_flag_rules` stops a build without them. With `ux` on, step 31 adds the Advanced Forecasts tab to the Revenue Cloud app. The load creates the account `Acme` when the org has none. The flow's steps were run on a finished scratch org with qb, q3 and mfg data on 264 (2026-12-25), and in one build of a new org with the `ent-badger` profile (264, 2026-12-26).

**UX assembly** (Step 31, `ux` flag) — Assembles and deploys the UX metadata (flexipages, layouts, applications, profiles, object bindings) via the UX assembler. Set `ux: false` to skip all UX assembly when testing feature deploys in isolation. See [Dynamic UX Assembly](../features/dynamic-ux-assembly.md).

**Scratch org seed data** (Step 32, `prepare_scratch`, `sample_data` flag; needs `qb` or `mfg`, whose pricing data creates the currencies its accounts use) — Inserts sample Account, Contact and BillingAccount records for demos and tests; no other data plan needs them first. They load on any org type; set `sample_data: false` to leave them out. (This ran earlier in prior releases; it now runs near the end so seed data lands after all metadata and feature bundles are in place.)

---

### Phase 8: Finalization (Steps 33–38)

**What happens:** All decision tables are refreshed, the MCP surface is set up when the `mcp` flag is on, the build's git provenance is stamped onto the org, and the build waits for the refreshes and the search index build started in step 27 to finish.

**Why it matters:** Decision tables must be refreshed last so they materialize the final state of all reference data; stamping the commit makes each org traceable back to the exact build that produced it; the wait means a build that reports success can be transacted against straight away.

**Decision table refresh** (Step 33) — Syncs pricing data and refreshes decision table categories. Pricing discovery and the default pricing tables always refresh; the asset, rating, and rating discovery categories only refresh when `rating` is on; the commerce category when `commerce` or `tso` is on; the PRM pricing category when `prm` and `prm_pricing` are on; the DRO category when `dro` is on. Decision tables are the lookup caches that the pricing and rating engines use at runtime — refreshing them ensures they reflect all the data loaded during the build. This must run after all data is in place because it materializes the current state of all reference data into the decision table engine.

**Step 34**: moved. The search index rebuild that ran here is now the last step of step 27, so later steps keep their numbers.

**Recycle Bin purge** (Step 35, `purge_recycle_bin`) — Permanently purges records the build deleted (re-loads, `deleteOldData`, cleanups) so they do not linger in the Recycle Bin. Runs on scratch orgs only, because the purge is org-wide and would also remove records other users deleted; on any other org the flow skips its step and purges nothing, although CumulusCI still reports the flow as completed. It runs the `empty_recycle_bin` task with `execute: true`, because the task by itself only previews. On a sandbox or other persistent org, run the task by hand: preview with `cci task run empty_recycle_bin --org <alias>`, read the counts, then add `-o execute true` to purge (`-o objects` limits both to the deleted records of the objects you name; child records that were deleted together with one of them are lost with it). Non-fatal by default.

**MCP surface** (Step 36, `mcp` flag) — Does nothing unless `mcp: true`. This step builds the repo's own MCP surface, which predates the GA Salesforce MCP Server (`platform/headless`, 264.15 and later). The build does not activate that server or register an agent for it: both are done on the org, in Setup and the Headless Toolkit app (`skills/mcp-integration/references/salesforce-mcp-server.md`; using the connector afterwards: `skills/mcp-integration/references/mcp-door.md`). With the flag on, the step deploys the `post_mcp` bundle (the `RLM_McpClient` External Client Application) and, with the `mcp_custom_server` flag on (the default), the `post_mcp_custom` bundle (the clone invocable behind the custom server's CLASSIC-bound tool, at API 68.0) and assigns its `RLM_McpSalesTransactions` permission set to the running user (other MCP users need it assigned too, or their clone calls fail), then, with `configure_mcp_servers` (`prepare_mcp` step 4), activates the hosted Revenue Cloud MCP servers in the task's list (`revenue-cloud`, `revenue-cloud-billing`, `revenue-configurator`) and builds the custom `RLMSalesTransactions` server via the Tooling API. Set `mcp_custom_server: false` to build only the ECA and the hosted servers. Off by default, for two reasons: the hosted `revenue-cloud` server needs the Revenue Cloud MCP pilot permission (or Slack for Revenue), which not every org shape has (without it the server activates but serves nothing), and the flow cannot finish the job on its own — each person still completes a browser OAuth login against the ECA, which no automation can do for them. On an org created on 264.15 or later the ECA deploy is refused and rolls back, because a new ECA can no longer add the `mcp_api` scope, so `mcp: true` fails the build there; the GA Salesforce MCP Server uses a registered agent instead (see `skills/mcp-integration/references/salesforce-mcp-server.md`). Enable with `mcp: true` (orgs created before 264.15 only). See `skills/mcp-integration/SKILL.md`.

**Git commit stamp** (Step 37) — Records the source git commit (build provenance) onto the org so a provisioned org can be traced back to the exact `prepare_rlm_org` build that produced it.

**Readiness wait** (Step 38, `wait_for_org_readiness`) — Steps 27 and 33 only start the search index build and the decision table refreshes; both finish on the platform a few minutes later. Until both finish the catalog cannot be browsed, and a Place Sales Transaction is refused with "Could not find product with ID". It waits on the tables named in step 33's `refresh_dt_*` steps: it reads them from `refresh_all_decision_tables`, evaluating each step's `when:` condition, so the list follows the same feature flags and logs at the start. Step 33's first step, `sync_pricing_data`, refreshes the active tables mapped to an active pricing recipe ([what "active" means](../../skills/pricing-setup/references/pricing-recipes.md#set-it-up)) but names none. Every table this repo maps is also in a `refresh_dt_*` list, the cost book table `RLM_CostBookEntries` included; one you map yourself is not waited on until you add it, in `cumulusci.yml`, to the list of a `refresh_dt_*` step that runs for your flags (`dt_activation_decision_tables` is not one). A table on that list that is missing from the org or not Active is logged and skipped, as the refresh skips it (if none is left, the step fails); tables off the list are not read. The step polls every 10 seconds (`poll_seconds`) until, in the same check, every listed table is built in this org (a full sync after the org was created) with no refresh running and none Stale or Failed (the verdict `check_decision_table_freshness` reports), and the search index has no build in flight and its newest build finished in this org completed and is on the active snapshot. A rebuild runs on a snapshot that is not active yet: one completed there is waited on until that snapshot is active. A refresh status it does not recognise counts as running, so the wait never passes on an unfamiliar value; one that finished with warnings passes and is logged as "Refresh finished with warnings". It fails straight away when the newest index build ended without completing, after two minutes if no index build is running or finished, after five minutes if listed tables are still pending with no refresh running and nothing changing (fix any failure reason, then run `refresh_decision_table` for them), and after 20 minutes (`timeout_seconds`) names what is still pending. It runs last so the async work has the longest head start, on every build: it reads `RLM_DecisionTableManagerController`, which `deploy_post_build_support` deploys whatever the flags (ad hoc on an org without it, it fails naming `deploy_post_build_support`). Run it ad hoc after a load that adds products, once you have run `refresh_all_decision_tables` and `rebuild_search_index`: `cci task run wait_for_org_readiness --org <cci_alias>`. The index check counts only builds finished after the last `rebuild_search_index` request, read from the CCI org config, so on a rerun against the same org an earlier build neither passes nor fails it. This works in one `cci flow run` and in the build harness, which runs each step as its own `cci` command. If the index was only ever rebuilt another way (the Build Catalog Index component), there is no request time and any build finished since the org was created counts.

---

## How Long Does It Take?

A default `prepare_rlm_org` build of a scratch org takes about 35 to 55 minutes when no step has to be run again; a template org build (the `cdo-template` scenario) took 66, 11 of them creating the org. `clm_data` is `false` by default, so these times do not include the CLM reference data. The longest steps are the metadata deployment in `prepare_core` (6 to 9 minutes for the whole step), then `prepare_billing`, `prepare_prm` and `prepare_ux` (2 to 4 minutes each). The readiness wait at the end (step 38) took under a minute; it can wait up to 20. [Measured: 2026-10 to 2026-12, 264, harness builds]

---

## Running the Build

Build a new org with the [build harness](build-harness.md). It creates the scratch org itself, records
each step, and can `resume` a failed or interrupted build:

```bash
# Creates an ent scratch org and runs the full build on it, with the default flags
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
```

Read [Before the first build](build-harness.md#before-the-first-build) for what it needs. The org lasts
[one day](org-operations.md#create-a-scratch-org) unless you raise `days`.

To use plain CumulusCI instead, register the org and run the flow yourself; the flow creates
the org on first use. This run can't resume: after a failure it starts again from the first step.

```bash
cci org scratch ent <alias>
cci flow run prepare_rlm_org --org <alias>
```

Other commands you may need:

```bash
# Check which flags are active
cci project info

# Run one sub-flow on its own on a built org, for example to re-run the constraints step
cci flow run prepare_constraints --org <alias>
```

Feature flags are not command-line options: `cci flow run ... -o <flag> <value>` fails
with "-o option for flows should contain __", because a flow's `-o` takes only
`task_name__option_name`. To change a flag, edit `project.custom` in `cumulusci.yml`
(and revert the edit afterwards if you do not want it permanent), or set it for one
build without editing the file: in the `flag_overrides` of a
[harness scenario](build-harness.md#scenario-model), in the `./tui-cci` Build Manager,
or with `./docker/rlm build --lite`.

When the build finishes, [verify the org](org-operations.md#verify-your-org).

---

## When Things Go Wrong

The most common failure points and how to address them:

**Permission set license assignment failures** — Usually caused by the org edition not supporting a particular license: some licenses are only available in specific editions (Enterprise, Unlimited, etc.). The build skips a license that `config/access_catalog.yml` lists as `when_available` when the org lacks it or has no free seat. Any other license the org lacks fails the step before anything is assigned, and the message names it.

**Metadata deployment failures** — Often caused by missing dependencies or settings incompatible with the org type. The `cleanup_settings_for_dev` task in Phase 1 handles most of these, but new settings introduced by Salesforce releases can cause unexpected failures.

**Data load failures** — Most commonly caused by SFDMU v5 composite key issues or missing prerequisite records. See `docs/references/sfdmu-composite-key-optimizations.md` for the primary reference on v5 migration changes and known bugs; `CLAUDE.md` covers the same rules in a developer-oriented format.

**Robot Framework failures** — The browser automation steps can fail if Chrome/ChromeDriver versions are mismatched or if Salesforce UI elements have changed between releases. Running `validate_setup` first catches ChromeDriver issues, including a browser/driver version mismatch. If Chrome crashes with "Unable to receive message from renderer" on Setup pages, see [org operations troubleshooting](org-operations.md#headless-robot-unable-to-receive-message-from-renderer-on-setup-pages).

**Decision table refresh timeouts** — Large decision tables can take several minutes to refresh. The platform has built-in timeout handling, but very large orgs may need retry.

---

## Key Concepts Glossary

- **CCI (CumulusCI)** — Open-source Salesforce project automation framework by Salesforce.org
- **SFDMU** — Salesforce Data Move Utility, a data migration tool
- **PCM** — Product Catalog Management, the Salesforce object model for products
- **DRO** — Dynamic Revenue Orchestration, the fulfillment planning engine
- **PUR** — Product Usage Resource, a rating object for usage-based products
- **PURP** — Product Usage Resource Policy (API name `ProductUsageResourcePolicy`), a policy governing usage resource rating behavior
- **PUG** — Product Usage Grant (API name `ProductUsageGrant`), the usage entitlement granted for a usage resource
- **CML** — Constraint Model Library, the product configuration rules engine
- **PSL** — Permission Set License, a Salesforce platform-level feature entitlement
- **PSG** — Permission Set Group, a bundle of permission sets
- **Decision Table** — A lookup structure used by pricing/rating engines at runtime
- **Expression Set** — A business logic rule evaluated during revenue transactions
- **Context Definition** — A mapping between a business process and its data model
- **TSO** — Trialforce Source Org, used to generate Salesforce trial orgs
- **CALM** — Customer Asset Lifecycle Management
