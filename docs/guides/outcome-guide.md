# Outcome Guide: what you can do with the skills

[Home](../../README.md) · [Documentation index](../index.md)
[Skill catalog](../../skills/README.md)

Start from the result you want, not from a skill name. Each section below lists
outcomes, what to ask your coding agent for, and the skill that covers each. The
[skill catalog](../../skills/README.md) is the agent's router, organized by task. This guide
is its companion for people: it is organized by outcome and says what you get back.

## How to use this guide

1. **Find your outcome** in the sections below, or in one of the
   [common journeys](#common-journeys).
2. **Name the outcome and its context to your agent.** Say the goal, the release or org
   you target, and whether it may change an org or should only read.
   Example: "Using the billing-operations skill, explain how an invoice run
   differs from an on-demand invoice, and list what I should check afterward."
3. **Read the tags on the answer.** Skills that describe product behavior mark where a
   statement comes from. Tags name the source, usually with its article, path, date or row:
   `[Help: <article>]` (the checked-in Salesforce Help snapshot), `[Repo: <path>]` (this
   repository's code and data), `[Measured: <date or row>]` (observed on an org),
   `[Platform behaviour, traced]` (read from platform behavior, not run), or `[inferred]`
   (reasoned, not confirmed). Other sources, such as `[Dev guide: <page>]`, follow the same
   pattern. Treat `[inferred]` and "not measured" as questions to settle on your org
   before you promise them to a customer.

You can start with no org, no clone and no build tools. Each skill says what reading
and planning from it needs, and what its other steps need, in a "Needs" line under its
title: for many the skill files alone (`knowledge`), for others the Salesforce CLI,
Python and the repository's files (`workstation`) or the build toolchain (`build`). To
get the skills, see the [install guide](agent-skill-discovery.md); to find out what your
setup can run, see [Get set up](#get-set-up) below.

## Get set up

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Connect my org, installing only what is missing | Use the CLI and Python I have or install them after asking me, sign me in, say whether the org is production, and run one read-only check | [Setup](../../skills/setup/SKILL.md) |
| Know what my setup can run, and what to install for more | Check which setups I have, list the skills I can use, and name the next step for each missing one | [Setup tiers](../../skills/setup-tiers/SKILL.md) |

## What a skill gives you, and what it does not

| A skill gives you | A skill does not |
|---|---|
| The decisions to make, with the options and their consequences | Make the commercial decision for you |
| The order to do things in, and what each step depends on | Replace a live check: a release not yet generally available can differ from its Help text |
| A verification step: what to query or run to prove it worked | Prove behavior it has not measured; it says "not measured" instead |
| Where this repository already ships the pattern (data plans, flows, templates) | Carry values from your own project; examples use neutral sample values |

## Plan from a customer's source

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Plan a build from a customer's spreadsheet, price list, policies or RFP before anything is built | Inventory the source, map each concept to Revenue Cloud, write golden tests, decisions, a build order and phases | [Implementation planning](../../skills/implementation-planning/SKILL.md) |

## Understand the platform

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Know which objects exist and how they relate | Explain the objects behind a business concept and write the query | [Data model](../../skills/revenue-cloud-data-model/SKILL.md) |
| Call Revenue Cloud APIs | Pick the endpoint, build the request, explain the response | [Business APIs](../../skills/rlm-business-apis/SKILL.md) |
| Check a product claim against the documentation | Ground the statement in the Help snapshot and cite the article | [Revenue Cloud docs](../../skills/revenue-cloud-docs/SKILL.md) |
| Set up or troubleshoot Contracts (CLM) | Walk contract types, lifecycle states, clauses and templates | [Salesforce Contracts](../../skills/salesforce-contracts/SKILL.md) |

## Model the offering

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Turn commercial offerings into a product catalog | Decide product vs attribute vs component, bundle shape, selling models, catalogs | [Product catalog modeling](../../skills/product-catalog-modeling/SKILL.md) |
| Load the catalog, change it or how reps browse it in an org, index it or copy a product | Load a plan and check it, edit records, change the browse flow or qualification procedure, rebuild the search index, deep clone, and read each change back | [Product catalog loading](../../skills/product-catalog-loading/SKILL.md) |
| Control what can be configured together | Write or debug bundle rules and explain why a rule did not take effect | [Constraint models](../../skills/constraint-models/SKILL.md) |
| Write or fix a data plan | Author or review an SFDMU data plan with safe reload behavior | [SFDMU data plans](../../skills/sfdmu-data-plans/SKILL.md) |

## Price it

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Set up Salesforce Pricing in an org | Walk enablement, permissions, price books, adjustment schedules, proration, revision policies | [Pricing setup](../../skills/pricing-setup/SKILL.md) |
| Configure how a price is calculated | Choose and order pricing elements (discounts, aggregates, revision, and others) | [Pricing procedures](../../skills/pricing-procedures/SKILL.md) |
| Wire recipes, procedures and lookup mappings in this repository's build | Sequence the layers (CCI tasks, flows, datasets) so a pricing change lands in dependency order | [Pricing wiring](../../skills/pricing-wiring/SKILL.md) |
| Edit a pricing, rating or qualification procedure | Read, change and activate an expression set | [Expression sets](../../skills/expression-sets/SKILL.md) |
| Find out why a price is wrong, missing or stale | Read the stored line, the waterfall and the lookups, and name the cause before changing anything | [Pricing debug](../../skills/pricing-debug/SKILL.md) |
| Fix a price that disagrees with its source data | Check whether a lookup is stale, refresh it, confirm | [Decision tables](../../skills/decision-tables/SKILL.md) |
| Feed more data into pricing | Extend a context definition and its mappings | [Context Service](../../skills/context-service/SKILL.md) |

## Sell it: quotes, approvals and documents

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Configure or demonstrate the quote and order line editor | Set columns, groups and action buttons; explain a blank price or reset attribute | [Transaction line editor](../../skills/transaction-line-editor/SKILL.md) |
| Quote a multi-year deal with stepped periods | Build and verify a ramp quote and its per-period uplift | [Ramped quotes](../../skills/ramped-quotes/SKILL.md) |
| Handle several pricing rounds on one deal | Clone a quote into a round, say what carries over, choose the winning round | [Quote negotiation rounds](../../skills/quote-negotiation-rounds/SKILL.md) |
| Add sign-off rules to a quote | Map an approval matrix and test submit, review and recall | [Advanced approvals](../../skills/advanced-approvals/SKILL.md) |
| Apply a promotion to a quote line on an existing org (manual runbook, not part of a default build) | Create, activate, apply, verify and revert a Unified Promotion, or explain why one did not match a line | [Promotions](../../skills/promotions/SKILL.md) |
| Produce the customer document | Build or fix a `.docx` template and verify generated output | [Document generation](../../skills/document-generation/SKILL.md) |
| Fix a document data mapping | Author and debug the OmniDataTransform behind a template | [ODT authoring](../../skills/odt-authoring/SKILL.md) |

## Fulfill, bill and collect

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Orchestrate fulfillment of an order | Design decomposition, steps and dependencies; load them as data | [DRO plans](../../skills/dro-plans/SKILL.md) |
| Decide how a line is billed | Choose billing frequency, advance or arrears treatment, milestones and payment terms | [Billing setup](../../skills/billing-setup/SKILL.md) |
| Run invoicing after billing setup and read it back | Explain schedules, invoice runs and previews, and tax, and what to query to confirm each | [Billing operations](../../skills/billing-operations/SKILL.md) |
| Take payments, credit an invoice, write off a short payment, and close the books | Explain payment runs, application rules, refunds, memos, write-off effects, period close and the ledger, and what to query to confirm each | [Billing payments](../../skills/billing-payments/SKILL.md) |
| Set up and read back collections | Explain collection plans, promises to pay, dunning, late fees and disputes, the specialist permissions, and read plans back without mistaking a refused read for zero | [Collections](../../skills/collections/SKILL.md) |

Billing is split on purpose: **billing setup** decides how a line bills;
**billing operations** covers what happens once billing runs (schedules, invoices, tax);
**billing payments** covers settling and accounting for those invoices (payments, credits,
write-offs, period close, the ledger). **Collections** (Revenue Cloud Billing collections, not the FSC/Automotive
Collections and Recovery product) covers recovering what is overdue: plans, promises,
dunning, late fees and disputes.

## Meter and rate usage

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Set up usage resources, units, policies, grants, commitments and wallets | Walk the usage setup and what each piece is for | [Usage setup](../../skills/usage-consumption/references/usage-setup.md) |
| Define rates and how rating finds one | Set up rate cards, entries, tiers and adjustments; trace which table a lookup reads | [Rate management](../../skills/rate-management/SKILL.md) |
| Build, rate and verify a consumption demo | Create a usage asset, record usage, rate it and check the result | [Usage and consumption](../../skills/usage-consumption/SKILL.md) |
| Bill usage | Route to schedules and invoicing | [Billing operations](../../skills/billing-operations/SKILL.md) |

Usage runs through three skills: **usage and consumption** builds and verifies the
scenario, **rate management** owns rates and rating, and **billing operations** owns
the invoice. For a step-by-step walk-through, see the
[usage runbook](usage-consumption-runbook.md).

## Change and renew

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Know what happens when an asset is amended, swapped, canceled or renewed | Follow a change through reprice, order, activation and the asset | [Asset lifecycle changes](../../skills/asset-lifecycle-changes/SKILL.md) |
| Create renewal-ready test assets | Build assets across the renewal windows with lifecycle history | [Renewal asset creation](../../skills/renewal-asset-creation/SKILL.md) |

## Generate data, demos and training

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Produce volume transaction data | Plan, mint and inspect quotes, orders and invoices, and clean up what the skill can remove | [Transaction data harness](../../skills/txn-data-harness/SKILL.md) |
| Prepare a demo walkthrough | Generate the per-release demo script | [QB demo script](../../skills/qb-demo-script/SKILL.md) |
| Make a clone ready for a hands-on workshop | Capture seeded quotes and configuration, replay and verify | [DF workshop setup](../../skills/df-workshop-setup/SKILL.md) |
| Write or refresh enablement exercises | Author exercises grounded in the release documentation | [Release enablement](../../skills/release-enablement/SKILL.md) |

## Build and run an environment

Building an org is the advanced path: most rows here need a clone with the build
toolchain (`build`). If you work in an org somebody else built, start from
[Connect an org you were given](org-operations.md#connect-an-org-you-were-given).

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Set up my workstation to build orgs | Audit and install the toolchain without breaking it | [Toolchain](../../skills/toolchain/SKILL.md) |
| Build a new org | Build it through the harness, with progress and a report, and resume a failed build | [Build harness](../../skills/build-harness/SKILL.md) |
| Change an org you already have | Run single flows and tasks, and choose feature flags | [CCI orchestration](../../skills/cci-orchestration/SKILL.md) |
| Layer a customer-specific pack on a base build | Define or run a private overlay pack: manifest, loader behavior, resume and rerun checks | [Overlay pack](../../skills/overlay-pack/SKILL.md) |
| Operate a built org from a runner with no checkout | Produce paste-ready anonymous Apex (refresh decision tables, set the default app, enable Einstein and Agentforce settings) | [Headless org operations](../../skills/headless-org-operations/SKILL.md) |
| Build a partner development org | Choose the shape first: on 264 the default one stops at step 3. Then build it through the harness with its build-only flags, resume it if it stops, and check the checkout is left clean | [PDE org build](../../skills/pde-org-build/SKILL.md) |
| Connect an agent to an org through MCP | Stand up and inspect the MCP servers and client login | [MCP integration](../../skills/mcp-integration/SKILL.md) |
| Add a feature or metadata | Place it in the right directory and order | [Repository integration](../../skills/repo-integration/SKILL.md) |
| Pull UX changes made in an org back into source | Capture, review and apply drift | [UX assembly and retrieve](../../skills/repo-integration/references/ux-assembly-retrieve.md) |

## Diagnose and keep it correct

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Fix a failing build or deploy | Match the symptom to a cause and a fix | [Troubleshooting](../../skills/troubleshooting/SKILL.md) |
| Check the schema diagram against an org | Validate, refresh or certify the data-model diagram | [Schema validation](../../skills/schema-validation/SKILL.md) |
| Test org setup in a browser | Write and debug Robot Framework automation | [Robot testing](../../skills/robot-testing/SKILL.md) |
| Write or review Apex | Apply sharing, bulk-safe SOQL and DML, error handling and test patterns to a class | [Apex authoring](../../skills/apex-authoring/SKILL.md) |
| Write or review a Lightning web component | Check bindings, accessibility, render performance, error messages, ESLint and Jest | [LWC authoring](../../skills/lwc-authoring/SKILL.md) |
| Harden Apex security | Enforce CRUD and field-level security and permission sets | [Apex security hardening](../../skills/apex-security-hardening/SKILL.md) |

## Contribute

| I want to… | Ask the agent to… | Skill |
|---|---|---|
| Check documentation before a pull request | Compare docs against the code and configuration that changed | [Doc consistency](../../skills/doc-consistency/SKILL.md) |
| Add or change a skill | Author, register and test it | [Skill authoring](../../skills/skill-authoring/SKILL.md) |
| Handle review comments | Verify each finding, fix the class, reply and resolve | [Audit review](../../skills/audit-review/SKILL.md) |

See [CONTRIBUTING.md](../../CONTRIBUTING.md) for the contribution rules.

## Common journeys

Chain skills in this order. Each step names the decision or proof it produces.

**Plan the build of a Revenue Cloud implementation**
1. [Implementation planning](../../skills/implementation-planning/SKILL.md):
   start here with the customer's source; it produces the inventory, golden tests,
   decisions, build order and phases, and names the skills below for each phase.
2. [Data model](../../skills/revenue-cloud-data-model/SKILL.md):
   find the objects the scope touches.
3. [Product catalog modeling](../../skills/product-catalog-modeling/SKILL.md) and
   [constraint models](../../skills/constraint-models/SKILL.md):
   decide the catalog shape and the configuration rules.
4. [Pricing setup](../../skills/pricing-setup/SKILL.md) and
   [pricing procedures](../../skills/pricing-procedures/SKILL.md):
   decide how prices are calculated.
5. [Advanced approvals](../../skills/advanced-approvals/SKILL.md) and
   [quote negotiation rounds](../../skills/quote-negotiation-rounds/SKILL.md):
   decide sign-off rules and how several pricing rounds on a deal are handled, if the source has them.
6. [Asset lifecycle changes](../../skills/asset-lifecycle-changes/SKILL.md):
   decide what amendments, cancellations and renewals must do before promising numbers.
7. [Billing setup](../../skills/billing-setup/SKILL.md) and
   [rate management](../../skills/rate-management/SKILL.md):
   decide how lines bill and usage is rated.
8. [Billing operations](../../skills/billing-operations/SKILL.md) and
   [billing payments](../../skills/billing-payments/SKILL.md):
   decide the operate side (invoice runs and tax; payments and the ledger).
9. [SFDMU data plans](../../skills/sfdmu-data-plans/SKILL.md):
   decide how the catalog and pricing data will be loaded (plans, operations, externalIds); [overlay pack](../../skills/overlay-pack/SKILL.md)
   when the build repeats on a private pack.

**Sell, fulfill, bill and collect**
1. [Transaction line editor](../../skills/transaction-line-editor/SKILL.md): quote and order lines;
   [quote negotiation rounds](../../skills/quote-negotiation-rounds/SKILL.md) when a deal has rounds.
2. [Advanced approvals](../../skills/advanced-approvals/SKILL.md): submit, review and recall.
3. [DRO plans](../../skills/dro-plans/SKILL.md): fulfillment configuration for the order, and the
   runtime plan to verify.
4. [Billing setup](../../skills/billing-setup/SKILL.md),
   [billing operations](../../skills/billing-operations/SKILL.md) and
   [billing payments](../../skills/billing-payments/SKILL.md): bill the order, take the payment and read both back.
5. [Collections](../../skills/collections/SKILL.md): recover what is overdue.

**Prove quote to cash on a scratch org**
1. [Build harness](../../skills/build-harness/SKILL.md): build the org.
2. [Transaction data harness](../../skills/txn-data-harness/SKILL.md):
   run a quote through order, activation, invoice, credit and payment; the
   [Quote-to-Cash Runbook](quote-to-cash-runbook.md) has the one command and the
   stage-by-stage checks.
   If the build includes fulfillment, [DRO plans](../../skills/dro-plans/SKILL.md)
   covers the plan the order generates and how to verify it.
3. [Asset lifecycle changes](../../skills/asset-lifecycle-changes/SKILL.md):
   amend, cancel and renew the result.
4. [Troubleshooting](../../skills/troubleshooting/SKILL.md): when a step fails.

**Prepare a usage-based demo**
1. [Usage setup](../../skills/usage-consumption/references/usage-setup.md):
   resources, grants, commitments.
2. [Rate management](../../skills/rate-management/SKILL.md): rate cards and rating.
3. [Usage and consumption](../../skills/usage-consumption/SKILL.md):
   build the asset, record usage, rate, verify.
4. [Billing operations](../../skills/billing-operations/SKILL.md):
   invoice it and read it back.

**Get a clone ready for a hands-on session**
1. [QB demo script](../../skills/qb-demo-script/SKILL.md): the walkthrough.
2. [DF workshop setup](../../skills/df-workshop-setup/SKILL.md):
   capture, replay and verify the seeded state.
3. [Release enablement](../../skills/release-enablement/SKILL.md): the exercises.

## When there is no skill yet

Some areas have no owning skill. Start from
[Revenue Cloud docs](../../skills/revenue-cloud-docs/SKILL.md) and the Help snapshot.
The router's [Help area map](../../skills/README.md#help-area-to-owning-skill)
lists the current gaps. Ask the agent to say which claims come from Help and which it
infers, and settle the inferred ones on an org before you rely on them.
