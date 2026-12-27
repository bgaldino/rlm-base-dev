# Documentation

[Home](../README.md) · [Skill catalog](../skills/README.md)

## Start here

Using the skills on an org somebody else built starts with no clone and no build tools.
Each skill's "Needs" line says what its steps ask for beyond that:

| Goal | Guide |
|---|---|
| Install the skills in your coding agent, with no clone | [Use the skills in your coding agent](guides/agent-skill-discovery.md) |
| Connect your org and install only what is missing, with your agent running the steps | [Setup skill](../skills/setup/SKILL.md) |
| Find out what your setup can run, and what the rest would take | [Setup tiers skill](../skills/setup-tiers/SKILL.md) |
| Give your agent a first task | [Skills quick start](../README.md#start-with-a-skill) |
| Find the skill for an outcome, and the order to chain them | [Outcome guide](guides/outcome-guide.md) |
| Prepare for a partner enablement workshop (browser path: no install; connected-agent path: a clone) | [Partner workshop prep](guides/partner-workshop-prep.md) |

Guides that assume the repository's files (a clone, or a plugin install), and references:

| Goal | Guide |
|---|---|
| Copy a starter prompt for your agent | [Example prompts](guides/example-prompts.md) |
| Enable native skill discovery in a clone, or use the catalog fallback | [Use the skills in your coding agent](guides/agent-skill-discovery.md#use-a-clone) |
| See what changed since the last release tag | [What's new](guides/whats-new.md) |
| Browse or validate datasets | [Data plans](guides/data-plans.md) |
| Find source files and generated outputs | [Repository layout](references/repository-layout.md) |

Building an org is the advanced path, and needs a clone with the build toolchain:

| Goal | Guide |
|---|---|
| Install the build toolchain | [Local installation](guides/local-installation.md) |
| Use the container or a devcontainer | [Docker environment](../docker/README.md) |
| Build, configure or troubleshoot an org, or connect one spun from a template | [Org operations](guides/org-operations.md) |
| Understand the environment build | [Build process](guides/prepare-rlm-org-build-guide.md) |

## CumulusCI references

These references are generated from `cumulusci.yml`; use them for task options,
flow ordering and feature-flag conditions.

- [Tasks](../skills/cci-orchestration/references/tasks-reference.md)
- [Flows](../skills/cci-orchestration/references/flows-reference.md)
- [Feature flags](../skills/cci-orchestration/references/feature-flags.md)
- [Authoring custom tasks](../skills/cci-orchestration/references/custom-task-authoring.md)

## Primary Guides

| Document | Description |
|----------|-------------|
| [Dev Environment Setup](guides/dev-environment-setup.md) | Canonical local toolchain architecture — shell config layout, direnv `.envrc` per-project pinning, major-line update strategy, replication on new workstations |
| [Constraints Utility Guide](../datasets/constraints/README.md) | CML constraint model export, import, validate -- architecture, workflows, polymorphic resolution |
| [Constraints Setup](guides/constraints-setup.md) | `prepare_constraints` flow order, feature flags, deployment phases |
| [CumulusCI Tasks Reference](../skills/cci-orchestration/references/tasks-reference.md) | Generated CCI task reference; flow and feature flag references live alongside it |
| [Decision Table Examples](references/decision-table-examples.md) | Comprehensive examples for Decision Table management tasks |
| [Decision Table API Reference](references/decision-table-api-reference.md) | Programmatic management of Decision Table definitions and data |
| [Expression Set API Reference](references/expression-set-connect-api-reference.md) | Setup and administration of Expression Sets and pricing procedures |
| [Revenue Cloud Permissions](references/revenue-cloud-permissions.md) | Permission set licenses, groups, feature flags, and assignment order |
| [Task Examples](references/task-examples.md) | Examples for Flow and Expression Set management tasks |
| [Context Service Utility](references/context-service-utility.md) | Context Service utility usage and plan examples |
| [Context Service PATCH Shapes](references/context-service-patch-shapes.md) | Reference for the Context Service Connect/SObject PATCH request shapes (node mapping, attribute, transient, default-mapping) used by the standalone toolkit |
| [DocGen Setup](guides/docgen-setup.md) | Document Generation architecture, deployment flow, Metadata API binary bug, seller token implementation |
| [Transaction Data Harness](guides/txn-data-harness.md) | Standalone tool that mints high-volume demo data (Quotes → Orders → Posted Invoices) by driving the real transaction lifecycle; usage, verification, cleanup |
| [Quote-to-Cash Runbook](guides/quote-to-cash-runbook.md) | One transaction from quote to an applied payment: `cli quote-to-cash`, the opt-in `verify_quote_to_cash` CCI task for a built org, and a stage-by-stage procedure with the verifier after each stage |
| [Usage & Consumption Runbook](guides/usage-consumption-runbook.md) | Step-by-step: build a backdated asset, record usage, orchestrate, verify, reset — plus a symptom→cause table for when a consumption demo misbehaves |
| [Manufacturing Demo Runbooks](guides/manufacturing-demo-runbooks.md) | Build and show the Badger manufacturing demo: [sales agreement](guides/manufacturing-sales-agreement-runbook.md), [service contract and invoice](guides/manufacturing-service-contract-runbook.md), [product configurator](guides/manufacturing-configurator-runbook.md), [guided selling](guides/manufacturing-guided-selling-runbook.md), [forecast and rebates](guides/manufacturing-forecast-and-rebates-runbook.md), [documents](guides/manufacturing-documents-runbook.md) |
| [Manufacturing Demo Guide](guides/manufacturing-demo-guide.md) | What a presenter sees at the main steps of the six runbooks: pictures, each linked to its step |
| [Contract Pricing](guides/contract-pricing.md) | How contract prices and discounts reach quote lines through `RLM_DefaultPricingProcedure`, amendment behavior, changing the contract on a priced quote, setup checklist and known limits |
| [QB Consumption Demo Scenarios](guides/qb-consumption-demo-scenarios.md) | Ten usage/consumption demo scenarios (1–8 historically verified on Release 262; scenario 6 requires re-verification with current grant sizes; 9 platform-blocked; 10 verified on Release 264), with worked arithmetic and execution-order guidance |
| [Post-Billing Portal](guides/post-billing-portal.md) | Billing portal module setup and deployment |
| [Lightning Themes](guides/lightning-themes.md) | How the build deploys and activates the QuantumBit theme without clicks (`activeThemeName` in `LightningExperience` settings), and how to ship your own theme the same way |
| [Known limitations for Release 264](guides/known-limitations-264.md) | Features the build does not provision (approvals add-ons, tax engine extension, payment gateways, Data 360 billing features) |
| [Prepare RLM Org Build Guide](guides/prepare-rlm-org-build-guide.md) | Walkthrough of the `prepare_rlm_org` flow steps |
| [CCI / SF CLI Token Workaround](guides/cci-sf-cli-token-workaround.md) | `INVALID_AUTH_HEADER` on a healthy scratch org — fixed in CumulusCI 4.10.1; history and personal cleanup |
| [Build Harness](guides/build-harness.md) | Build harness profiles, resume, and reporting |

## Analysis & Planning

| Document | Description |
|----------|-------------|
| [Composite Key Optimizations](references/sfdmu-composite-key-optimizations.md) | SFDMU v5 migration, composite key analysis, idempotency verification |
| [SFDMU Data-Shape Layering](analysis/sfdmu-data-shape-layering.md) | How plans reload without deleting, shape ownership, adding a shape, remaining destructive operations |

## SFDMU Data Plan READMEs

Each SFDMU data plan has its own detailed README documenting objects, fields, load order, external IDs, and optimization opportunities:

- [qb-pcm README](../datasets/sfdmu/qb/en-US/qb-pcm/README.md) -- Product Catalog Management
- [qb-pricing README](../datasets/sfdmu/qb/en-US/qb-pricing/README.md) -- Pricing
- [qb-price-revision README](../datasets/sfdmu/qb/en-US/qb-price-revision/README.md) -- CPI index rates and price revision policies
- [qb-tax README](../datasets/sfdmu/qb/en-US/qb-tax/README.md) -- Tax
- [qb-billing README](../datasets/sfdmu/qb/en-US/qb-billing/README.md) -- Billing
- [qb-dro README](../datasets/sfdmu/qb/en-US/qb-dro/README.md) -- Dynamic Revenue Orchestration
- [qb-transactionprocessingtypes README](../datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes/README.md) -- Transaction Processing Types
- [qb-rating README](../datasets/sfdmu/qb/en-US/qb-rating/README.md) -- Rating
- [qb-rating-entitlements README](../datasets/sfdmu/qb/en-US/qb-rating-entitlements/README.md) -- Rating policies and grants
- [qb-rates README](../datasets/sfdmu/qb/en-US/qb-rates/README.md) -- Rates
- [qb-prm README](../datasets/sfdmu/qb/en-US/qb-prm/README.md) -- Partner Relationship Management
- [qb-prm-pricing README](../datasets/sfdmu/qb/en-US/qb-prm-pricing/README.md) -- PRM Pricing Overlay
- [qb-approvals README](../datasets/sfdmu/qb/en-US/qb-approvals/README.md) -- Advanced Approvals notification records
- [qb-clm README](../datasets/sfdmu/qb/en-US/qb-clm/README.md) -- Contract clauses and lifecycle state definitions
- [qb-guidedselling-products README](../datasets/sfdmu/qb/en-US/qb-guidedselling-products/README.md) -- Guided-selling attributes for existing products
- [procedure-plans README](../datasets/sfdmu/procedure-plans/README.md) -- Procedure Plans
- [mfg README](../datasets/sfdmu/mfg/README.md) -- Manufacturing data shape (add plans under mfg/en-US/; same patterns as qb)

## Features

| Document | Description |
|----------|-------------|
| [Composable Quote Approvals](features/composable-quote-approvals.md) | The shipped quote approval workflow and its approval chains |
| [Dynamic UX Assembly](features/dynamic-ux-assembly.md) | UX templates, feature patches, and metadata assembly |
| [E2E Test Framework](features/e2e-test-framework.md) | End-to-end UI tests, shadow DOM handling, and debugging |
| [Git Commit Stamping](features/git-commit-stamping.md) | Build provenance recorded in Salesforce orgs |
| [Headless Configurator Context Plan](features/headless-configurator-context-plan.md) | Historical design record (2026-03) for headless configurator context mapping; nothing in it ships here |

## Robot Framework

- [Robot Setup README](../robot/rlm-base/tests/setup/README.md) -- Browser automation for setup page toggles and picklists (Document Builder, Constraints Settings, Revenue Settings, Pricing Setup, Product Discovery, Timeline)
- [E2E Test Framework](features/e2e-test-framework.md) -- End-to-end UI tests (Quote-to-Order flow), shadow DOM architecture, and debugging guide

## Configuration Files

- **`cumulusci.yml`** -- Main CumulusCI configuration with all tasks, flows, and project settings
- **`sfdx-project.json`** -- Salesforce DX project configuration
- **`orgs/`** -- Scratch org definition files for different scenarios

## Release context

Which release each branch carries is recorded in one place: [README → Branch Information](../README.md#branch-information). The references below are for Release 264 (Winter '27, API v68.0).

Use the checked-in Winter '27 references below for Release 264. Verify behavior against a live 264 org where documentation and implementation disagree; an upgraded 262 org can retain settings and schema that a fresh 264 org lacks. A scratch org takes the release of the Dev Hub that creates it, so a 264 org needs a Dev Hub on 264 (API v68.0), regardless of branch.

## Release 264 Salesforce references

- [Revenue Management Developer Guide — Winter '27 snapshot](salesforce/264/dev-guide/index.md)
- [Salesforce Help — Winter '27 snapshot](salesforce/264/help/index.md)

These are checked-in snapshots, not continuously updated documentation. Each index records its capture date, coverage, and capture errors.

## Where a new document goes

All `.md` files under `docs/` use **lower-kebab-case** filenames.
Placement:

| Directory | Content |
|-----------|---------|
| `docs/guides/` | How-to guides (constraints setup, docgen, build guides) |
| `docs/references/` | Reference material (CCI tasks, permissions, decision tables) |
| `docs/analysis/` | Technical analysis documents |
| `docs/features/` | Feature design docs (UX assembly, E2E framework, etc.) |
| `docs/api/` | API documentation and interactive viewers |
| `docs/enablement/` | Hands-on exercises: `master/` (living source), `{version}/` (release extracts), `_template/` |
| `docs/erds/` | ERD diagrams (Mermaid source + HTML viewer) |
| `docs/salesforce/{version}/` | Per-release feature indexes and Help portal snapshots |

## Additional Resources

- [CumulusCI Documentation](https://cumulusci.readthedocs.io/)
- [Salesforce CLI Documentation](https://developer.salesforce.com/docs/atlas.en-us.sfdx_cli_reference.meta/sfdx_cli_reference/)
- [SFDMU Documentation](https://help.sfdmu.com/)
- [Revenue Management Developer Guide](https://developer.salesforce.com/docs/atlas.en-us.revenue_lifecycle_management_dev_guide.meta/revenue_lifecycle_management_dev_guide/rlm_get_started.htm) (latest online version; not pinned to 264)
- [Revenue Cloud Developer Guide (Release 260)](https://developer.salesforce.com/docs/atlas.en-us.260.0.revenue_lifecycle_management_dev_guide.meta/revenue_lifecycle_management_dev_guide/rlm_get_started.htm) (historical reference)
- [Revenue Cloud Help Documentation](https://help.salesforce.com/s/articleView?id=ind.revenue_lifecycle_management_get_started.htm&type=5)
