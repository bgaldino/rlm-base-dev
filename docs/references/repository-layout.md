# Repository Layout

[Home](../../README.md) · [Documentation](../index.md)

Use the [skill catalog](../../skills/README.md) to find task guidance and
[AGENTS.md](../../AGENTS.md) for source-of-truth and generated-file rules.
The map shows selected paths, not every directory in the repository. It is the layout
of a clone; a skills-only install carries the skill folders alone
([what each install route carries](../guides/agent-skill-discovery.md#install-routes)).


```
rlm-base-dev/
├── skills/                     # The skills library: one folder per skill (the one copy; edit here)
│   ├── README.md               # Skill catalog and router
│   ├── setup-tiers/            # Finds out what a setup can run; ships its own detector script
│   └── ...                     # One folder per skill, each with a SKILL.md
├── .agents/skills/             # Links into skills/ for Codex and compatible clients
├── .claude/skills/             # Links into skills/ for Claude Code
├── .cursor/                    # Cursor rules/ and commands/
├── .claude-plugin/             # Claude Code plugin: plugin.json and marketplace.json
├── .codex-plugin/              # Codex plugin manifest (plugin.json)
├── skills.sh.json              # Points the `npx skills add` installer at skills/
├── force-app/                  # Main Salesforce metadata (source format)
│                               # NOTE: flexipages/, layouts/, and certain object/*.object-meta.xml
│                               #       have been moved to templates/ — those paths are forceignored
├── templates/                  # Source-of-truth templates for dynamic UX assembly
│   ├── flexipages/             # See docs/features/dynamic-ux-assembly.md
│   │   ├── base/               # Base flexipages, including RLM_Order_Record_Page (moved from force-app)
│   │   ├── standalone/         # One canonical version per page, one feature dir per page
│   │   │   ├── billing/        # Billing + usage/rating object pages (assembled when billing=true)
│   │   │   └── ...             # billing_ui, collections, constraints, mfg_core, payments, prm_pricing
│   │   └── patches/            # YAML semantic patch files per feature (additive component changes)
│   ├── layouts/
│   │   ├── base/               # Base layouts (moved from force-app)
│   │   ├── billing/            # Billing-specific layouts
│   │   ├── constraints/        # OrderItem + QuoteLineItem overrides
│   │   └── mfg_core/           # Service contract layout with the Entitlements list
│   ├── applications/           # RLM_Revenue_Cloud variants (base, quantumbit, tso) + standalones
│   │   ├── conditional/        # Apps that a flag adds (billing, billing_ui, collections, mfg_rebates)
│   │   └── patches/            # Feature-conditional app patches: page overrides, tabs, and the Badger header color
│   ├── appMenus/
│   │   └── base/               # AppSwitcher snapshot (reference only; not assembled/deployed — order applied via reorder_app_launcher)
│   ├── objects/                # Object-level UX bindings + compact layouts + list views
│   │   ├── base/               # Always-on (actionOverrides, compactLayoutAssignment, compactLayouts, listViews)
│   │   ├── billing/            # Billing feature (TransactionJournal)
│   │   └── collections/        # Collections feature
│   └── profiles/
│       ├── base/               # Canonical profiles: Admin, RLM Sales Representative, RLM Custom Partner Community User
│       └── patches/            # Feature-specific profile patches (billing, collections, constraints, mfg_core, mfg_rebates, prm)
├── unpackaged/                 # Conditional metadata (deployed based on flags)
│   ├── pre/                    # Pre-deployment metadata
│   │   ├── 5_decisiontables/   # Decision tables (structural edits to active ones: deactivate_changed_decision_tables)
│   │   └── 6_fields/           # Custom fields core context plans map before the first procedure deploy
│   ├── post_agent_access/      # Revenue Cloud agent tool access permission sets (prepare_agents step 11)
│   ├── post_analytics_settings/ # The Data Pipelines setting (analytics flag)
│   ├── post_approvals/         # Approvals metadata
│   ├── post_badger/            # Badger theme and logos, the manufacturing demo brand (badger flag)
│   ├── post_billing/           # Billing metadata (objects, flows, settings, quickActions)
│   ├── post_billing_email_template_settings/ # Selects the Default Invoice Email Template (prepare_billing step 15)
│   ├── post_billing_id_settings/ # Billing settings with org-specific record IDs (XPath transforms)
│   ├── post_billing_template_settings/ # Re-enable invoice toggles (preview/document template auto-creation, cycle step 3)
│   ├── post_billing_ui/        # Billing UI components, controllers, actions, and permissions
│   ├── post_brand_placeholders/ # Grey logos for a build with no brand (quantumbit and badger off)
│   ├── post_build_support/     # What the build itself uses: build stamp type, readiness controller, bulk refresh flow (every build)
│   ├── post_commerce/          # Commerce metadata
│   ├── post_constraints/       # Constraints metadata
│   ├── post_docgen/            # Document Generation metadata
│   ├── post_guidedselling/     # Guided Selling: the shared part (guidedselling flag)
│   ├── post_guidedselling_access/ # Guided Selling for sellers: public group, sharing rules, permission set (guidedselling flag, with qb or mfg_guidedselling)
│   ├── post_integrations/      # Mock integrations: credentials, DRO integration providers
│   ├── post_manufacturing/     # Manufacturing flows and quick actions (mfg_core flag); core_assets and tso_perms: no build step deploys them
│   ├── post_manufacturing_aaf/ # Manufacturing account forecasting: fields, permission set, dimension, forecast set (mfg_aaf flag)
│   ├── post_manufacturing_core/ # Manufacturing fields, Apex, permission set and group (mfg_core flag)
│   ├── post_manufacturing_docgen/ # Manufacturing document templates: sales proposal and price contract (mfg_docgen flag)
│   ├── post_manufacturing_guidedselling/ # Manufacturing guided selling questions, scripts and product fields (mfg_guidedselling flag)
│   ├── post_manufacturing_rebates/ # Rebate calculation job and field mappings (mfg_rebates flag)
│   ├── post_manufacturing_settings/ # Manufacturing, Sales Agreement and Rebate settings, deployed first (mfg_core flag)
│   ├── post_mfg_images/        # Product images the manufacturing data names (mfg flag)
│   ├── post_payments/          # Payments webhook site (prepare_payments)
│   ├── post_prm/               # Partner Relationship Management metadata
│   ├── post_procedureplans/    # Procedure Plans metadata + RevenueManagement.settings
│   ├── post_promotions_settings/ # Unified Promotions settings (on-demand prepare_promotions)
│   ├── post_promotions_settings_tso/ # The same without the setting that blocks the configurator (prepare_promotions, tso flag)
│   ├── post_qb_guidedselling/  # QuantumBit guided selling questions and scripts (guidedselling and qb flags)
│   ├── post_qb_images/         # Product images the qb data names (prepare_product_data, qb flag)
│   ├── post_quantumbit/        # QuantumBit theme, brand images and demo-only metadata (quantumbit flag)
│   ├── post_tso/               # TSO-specific metadata
│   ├── post_ux/                # Assembled UX output (git-tracked); regenerated by assemble_and_deploy_ux — do not edit directly
│   └── post_utils/             # Optional demo and admin tools (flag utils)
├── tasks/                      # Custom CumulusCI Python task modules
│   ├── rlm_cml.py              # CML constraint utility (ExportCML, ImportCML, ValidateCML)
│   ├── rlm_sfdmu.py            # SFDMU data loading tasks
│   ├── rlm_ux_assembly.py      # CCI wrapper for scripts/ux/ assembly (AssembleAndDeployUX)
│   ├── rlm_manage_decision_tables.py
│   ├── rlm_manage_expression_sets.py
│   ├── rlm_manage_flows.py
│   ├── rlm_manage_transaction_processing_types.py
│   ├── rlm_context_service.py
│   ├── rlm_extend_stdctx.py
│   ├── rlm_enable_document_builder_toggle.py
│   ├── rlm_enable_revenue_insights.py
│   ├── rlm_enable_clm_context_service.py
│   ├── rlm_enable_constraints_settings.py
│   ├── rlm_configure_revenue_settings.py
│   ├── rlm_reconfigure_expression_set.py
│   ├── rlm_create_procedure_plan_def.py
│   ├── rlm_refresh_decision_table.py
│   ├── rlm_sync_pricing_data.py
│   ├── rlm_repair_pricing_schedules.py
│   ├── rlm_cleanup_settings.py
│   ├── rlm_assign_permission_set_groups.py
│   ├── rlm_recalculate_permission_set_groups.py
│   ├── rlm_deactivate_changed_decision_tables.py
│   └── soql_utils.py
├── robot/                      # Robot Framework tests
│   └── rlm-base/
│       ├── resources/          # Shared keywords (E2ECommon.robot), API library, WebDriver helpers
│       ├── variables/          # Test data defaults, timeouts, feature flags (E2EVariables.robot)
│       ├── tests/setup/        # Setup page automation (Document Builder, Constraints, Revenue Settings)
│       ├── tests/e2e/          # E2E UI tests (quote_to_order, setup_quote, order_from_quote, reset_account)
│       └── results/            # Runtime output (gitignored)
├── datasets/                   # Data plans
│   ├── sfdmu/                  # SFDMU data plans
│   │   ├── qb/en-US/           # QuantumBit checked-in plans (see data-plan guide for usage)
│   │   │   ├── qb-pcm/
│   │   │   ├── qb-pricing/
│   │   │   ├── qb-price-revision/
│   │   │   ├── qb-tax/
│   │   │   ├── qb-billing/
│   │   │   ├── qb-dro/
│   │   │   ├── qb-transactionprocessingtypes/
│   │   │   ├── qb-rating/
│   │   │   ├── qb-rating-entitlements/
│   │   │   ├── qb-rates/
│   │   │   ├── qb-prm/
│   │   │   ├── qb-prm-pricing/
│   │   │   ├── qb-approvals/
│   │   │   ├── qb-clm/
│   │   │   └── qb-guidedselling-products/
│   │   ├── mfg/en-US/          # Manufacturing data shape (e.g. mfg-pcm) — same patterns as qb
│   │   └── procedure-plans/    # Procedure Plans data plan (sections + options)
│   ├── constraints/            # CML constraint model data plans
│   │   ├── qb/
│   │   │   ├── QuantumBitBundle/
│   │   │   └── Server2/
│   │   └── README.md           # Constraints utility guide
│   └── context_plans/          # Context definition update plans (JSON manifests)
│       ├── ConstraintEngineNodeStatus/  # Adds ConstraintEngineNodeStatus to SalesTransaction context
│       │   ├── manifest.json
│       │   └── contexts/
│       └── archive/            # Archived/previous context plans
├── scripts/                    # Utility scripts
│   ├── apex/                   # Anonymous Apex scripts
│   ├── ux/                     # CCI-free UX assembly + drift tooling (ux_tool.py: assemble, retrieve, diff, writeback)
│   ├── build_stamp/            # Build stamp read/write (python -m scripts.build_stamp): collects, writes, reads back and parses RLM_Build_Info__mdt records; used by stamp_git_commit, the harness and the skills
│   ├── bash/                   # Bash scripts
│   ├── setup_ui/               # Playwright scripts for Setup pages, run in .venv-ui by a CCI task
│   ├── sync_appmenu_from_user.py  # Retrieve running user's App Launcher order into templates/appMenus/base/ (no deploy)
│   ├── post_process_extraction.py # Add $$ composite key columns after SFDMU extract
│   ├── expand_currency_pricing_data.py # Regenerate per-currency pricing rows (qb, q3, mfg)
│   ├── expand_currency_rates_data.py   # Regenerate per-currency qb-rates rows
│   ├── build_quote_to_asset.py    # Build a backdated Quote -> Order -> Asset chain for usage rating
│   ├── qb_usage.py                # Audit / report / orchestrate the usage-rating pipeline
│   ├── sfdmu_product_view.py      # Capture/compare what the configurator shows for a shape's products (layering check)
│   └── validate_sfdmu_v5_datasets.py # Validate/fix SFDMU v5 compliance
├── docs/                       # Documentation
│   ├── index.md                # Documentation entry point
│   ├── guides/                 # How-to setup and build process docs
│   │   ├── agent-skill-discovery.md
│   │   ├── build-harness.md
│   │   ├── constraints-setup.md
│   │   ├── contract-pricing.md
│   │   ├── data-plans.md
│   │   ├── local-installation.md
│   │   ├── org-operations.md
│   │   ├── dev-environment-setup.md
│   │   ├── docgen-setup.md
│   │   ├── example-prompts.md
│   │   ├── known-limitations-264.md
│   │   ├── outcome-guide.md
│   │   ├── post-billing-portal.md
│   │   ├── prepare-rlm-org-build-guide.md
│   │   ├── qb-consumption-demo-scenarios.md
│   │   ├── quote-to-cash-runbook.md
│   │   ├── txn-data-harness.md
│   │   └── usage-consumption-runbook.md
│   ├── references/             # Technical references and task/CLI examples
│   │   ├── context-definitions/
│   │   ├── context-service-patch-shapes.md
│   │   ├── context-service-utility.md
│   │   ├── decision-table-api-reference.md
│   │   ├── decision-table-examples.md
│   │   ├── expression-set-connect-api-reference.md
│   │   ├── expression-set-overlay-examples/
│   │   │   └── facility-quantity.overlay.example.json
│   │   ├── repository-layout.md
│   │   ├── revenue-cloud-permissions.md
│   │   ├── sfdmu-composite-key-optimizations.md
│   │   └── task-examples.md
│   ├── analysis/               # Curated technical analysis (agent-generated artifacts live in .agents/artifacts/)
│   │   ├── sfdmu-data-shape-layering.md
│   │   └── tooling-optimization-report.md
│   ├── features/               # Feature-specific design docs
│   │   ├── composable-quote-approvals.md
│   │   ├── dynamic-ux-assembly.md  # Dynamic UX assembly architecture, template layout, patch format, test plan
│   │   ├── e2e-test-framework.md
│   │   └── git-commit-stamping.md  # Build stamp schema v2: records, fields, payload, script, v1 compatibility
│   └── salesforce/             # Salesforce Help and developer documentation snapshots (Markdown)
├── config/                     # Access catalog (assign_org_access, report_org_access), per-shape baselines, feature flag rules (check_flag_rules), org needs registry (generate_skill_manifest.py)
├── orgs/                       # Scratch org definitions
├── cumulusci.yml               # CumulusCI configuration
├── sfdx-project.json           # Salesforce DX configuration
└── README.md                   # Skills-first project entry point
```
