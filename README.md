# Revenue Cloud Skills Library

**Skills, implementation patterns, and tools from Revenue Cloud Base Foundations.**

Give your coding agent Revenue Cloud knowledge, implementation patterns, and tools
to build, configure, and maintain Salesforce environments. The library brings
together skills grounded in documentation, metadata, and code, supported by
deployment automation and example datasets.

**[Start here](#start-here)** ·
**[Browse the skills](.cursor/skills/README.md)** ·
**[Explore the documentation](docs/index.md)** ·
**[Build an environment](#build-and-configure-an-org)**

**Which release this branch carries:** see [branch information](#branch-information) before
choosing an org or release.

## Start here

**You were given an org** (a workshop, a demo org, day-to-day work on an org somebody
else built): you can start with no clone and no build tools. What you can then run depends
on the skill: each one's "Needs" line says what its steps ask for, and some steps (loading
data, running a build task) still need a clone with the build toolchain.

1. [Install the skills](#install-the-skills) in your coding agent.
2. If you have the Salesforce CLI and are not signed in to the org yet:
   `sf org login web --alias <sf-alias> --instance-url <your org's URL>`.
   If you do not have the CLI, the [`setup-tiers` skill](.cursor/skills/setup-tiers/SKILL.md)
   points you to Salesforce's [install page](https://developer.salesforce.com/tools/salesforcecli).
   An org spun from a template also needs a one-time refresh of its decision tables and
   search index. Ask whoever gave you the org whether it was done. If it was not, you do
   not need the build toolchain for it: on a QuantumBit build it can be done from inside the org
   ([the routes](docs/guides/org-operations.md#use-an-org-spun-from-a-trialforce-template)).
3. Ask your agent **"What can I do here?"** The
   [setup-tiers skill](.cursor/skills/setup-tiers/SKILL.md) checks what your setup has
   and says which skills you can run and what the rest would take.
4. [Give it a task](#start-with-a-skill).

**You want to build an org:** go to [Build and configure an org](#build-and-configure-an-org).

## Install the skills

You do not need to clone this repository to use the skills. In Claude Code, add the plugin:
`claude plugin marketplace add bgaldino/rlm-base-dev`, then
`claude plugin install revenue-cloud-foundations@rlm-base` (the installed copy is large; Codex
has the same plugin, and the guide gives its commands). In any client,
`npx skills add bgaldino/rlm-base-dev` (needs Node.js; the guide gives the version) installs the skill files alone,
as does the skills zip from a `skills-v<version>` release on the
[Releases page](https://github.com/bgaldino/rlm-base-dev/releases) once one is listed. The zip
has been tried in Claude Code, Codex and GitHub Copilot; the installer in a clean container, where
the GitHub Copilot CLI listed every skill, and per project, where Claude Code and Codex did. Every route and its details are in the
[install guide](docs/guides/agent-skill-discovery.md).

What you can run depends on your setup. The skills name four setups:

- the skill files alone (`knowledge`): most skills can be read and planned from;
- the Salesforce MCP Server connected to your org (`mcp`);
- the Salesforce CLI, Python and the repository's files from the plugin or a clone
  (`workstation`): running the repository's scripts against an org;
- a clone with the build toolchain (`build`): building an org.

Each skill's "Needs" line says which it asks for, to plan and to run, and the
[install guide](docs/guides/agent-skill-discovery.md#four-doors-what-each-setup-can-do)
has the full table.

## Start with a skill

1. **Open your coding agent** where the skills are installed, or in a clone of this repository.
2. **Give the agent a task.** Start with a prompt below or pick a capability from the table.
3. **Follow the selected skill.** It links to the relevant references, tools, and verification steps.

With the skills installed:

```text
I want to understand how products, pricing, and usage grants relate in
Revenue Cloud. Use the Revenue Cloud skills and tell me which ones you used.
```

In a clone, where the agent can also read the repository's references:

```text
Read AGENTS.md and the skill catalog in .cursor/skills/README.md.
Choose the relevant skill, then use the repository's references to explain
how products, pricing, and usage grants relate. Cite the files you use.
```

The skills are Markdown guides that any coding agent with file access can read. They
live under `.cursor/skills/` for historical reasons. Native skill discovery varies by
tool ([setup and verified clients](docs/guides/agent-skill-discovery.md)). In a clone,
[AGENTS.md](AGENTS.md) provides the shared project instructions and safety rules.

You can read and plan from the skills without connecting a Salesforce org. A skill's
steps often name scripts, datasets and references outside its own folder: the zip and
the installer do not carry those, the plugin and a clone do.

| I want to… | Start here |
|---|---|
| Plan a build from a customer's quoting spreadsheet, price list or RFP before anything is built | [Implementation planning](.cursor/skills/implementation-planning/SKILL.md) · [Overlay pack](.cursor/skills/overlay-pack/SKILL.md) |
| Understand Revenue Cloud objects and relationships | [Data model](.cursor/skills/revenue-cloud-data-model/SKILL.md) |
| Build integrations and work with Revenue Cloud APIs | [Business APIs](.cursor/skills/rlm-business-apis/SKILL.md) |
| Turn commercial offerings into a product catalog | [Product catalog modeling](.cursor/skills/product-catalog-modeling/SKILL.md) · [Constraint models](.cursor/skills/constraint-models/SKILL.md) |
| Set up pricing and control how a price is calculated | [Pricing setup](.cursor/skills/pricing-setup/SKILL.md) · [Pricing procedures](.cursor/skills/pricing-procedures/SKILL.md) · [Pricing wiring](.cursor/skills/pricing-wiring/SKILL.md) (this repository's build order) |
| Edit procedures or fix a stale lookup | [Expression sets](.cursor/skills/expression-sets/SKILL.md) · [Decision tables](.cursor/skills/decision-tables/SKILL.md) |
| Extend context definitions and mappings | [Context Service](.cursor/skills/context-service/SKILL.md) |
| Configure quotes, ramps, approvals and negotiation rounds | [Line editor](.cursor/skills/transaction-line-editor/SKILL.md) · [Ramped quotes](.cursor/skills/ramped-quotes/SKILL.md) · [Advanced approvals](.cursor/skills/advanced-approvals/SKILL.md) · [Negotiation rounds](.cursor/skills/quote-negotiation-rounds/SKILL.md) |
| Decide how lines are billed, then run and verify billing | [Billing setup](.cursor/skills/billing-setup/SKILL.md) · [Billing operations](.cursor/skills/billing-operations/SKILL.md) |
| Set up usage and rates, then build and verify a consumption scenario | [Usage setup](.cursor/skills/usage-consumption/usage-setup.md) · [Rate management](.cursor/skills/rate-management/SKILL.md) · [Usage and consumption](.cursor/skills/usage-consumption/SKILL.md) |
| Set up collections and read back plans, promises and disputes | [Collections](.cursor/skills/collections/SKILL.md) |
| Apply a Unified Promotion to a quote line on an existing org (manual runbook, not in a default build) | [Promotions](.cursor/skills/promotions/SKILL.md) |
| Design and load order fulfillment (DRO) | [DRO plans](.cursor/skills/dro-plans/SKILL.md) |
| Follow an asset through amend, cancel and renew | [Asset lifecycle changes](.cursor/skills/asset-lifecycle-changes/SKILL.md) · [Renewal assets](.cursor/skills/renewal-asset-creation/SKILL.md) |
| Create document templates and data mappings | [Document generation](.cursor/skills/document-generation/SKILL.md) |
| Set up or troubleshoot Contracts (CLM) | [Salesforce Contracts](.cursor/skills/salesforce-contracts/SKILL.md) |
| Author or review SFDMU data plans | [SFDMU data plans](.cursor/skills/sfdmu-data-plans/SKILL.md) |
| Write or review Apex and Lightning web components | [Apex authoring](.cursor/skills/apex-authoring/SKILL.md) · [LWC authoring](.cursor/skills/lwc-authoring/SKILL.md) |
| Prepare a demo walkthrough or a hands-on workshop clone | [QB demo script](.cursor/skills/qb-demo-script/SKILL.md) · [DF workshop setup](.cursor/skills/df-workshop-setup/SKILL.md) |
| Operate a built org from a runner with no checkout of this repository | [Headless org operations](.cursor/skills/headless-org-operations/SKILL.md) |
| Generate transaction data for a demo or test | [Transaction data harness](.cursor/skills/txn-data-harness/SKILL.md) |
| Diagnose a build or deployment problem | [Troubleshooting](.cursor/skills/troubleshooting/SKILL.md) |

New here? Copy a starter from the **[example prompts](docs/guides/example-prompts.md)**.
Preparing for a partner workshop, using a chat assistant with pasted skills? Start with the
**[partner workshop prep guide](docs/guides/partner-workshop-prep.md)**.
For more outcomes, including the order to chain skills in, see the
**[outcome guide](docs/guides/outcome-guide.md)**. The agent's own router is the
**[complete skill catalog](.cursor/skills/README.md)**.

## What this repository provides

Revenue Cloud Base Foundations combines the skills library with automation for
Revenue Cloud, formerly Revenue Lifecycle Management (RLM):

- **Knowledge foundation:** checked-in Salesforce documentation, API references,
  data-model diagrams, metadata, and code to ground the agent's work.
- **Skills and tools:** task guides, scripts, and validation tools for building,
  configuring, troubleshooting, and maintaining environments.
- **Implementation patterns:** QuantumBit example datasets, constraint models,
  context mappings, metadata, and UX templates to inspect and adapt to your needs.

Examples and tools cover **product catalogs, pricing, billing, tax, contract
lifecycle management (CLM), rating, approvals, fulfillment (DRO) and collections**, and
more. Browse the [data plans](docs/guides/data-plans.md) and
[skill catalog](.cursor/skills/README.md).

**Skills guide the agent; the repository's tools execute the work.** The main
CumulusCI flow, `prepare_rlm_org`, coordinates deployment, data loading,
configuration, activation, and checks. Feature flags select the capabilities to
include. See the [build-process guide](docs/guides/prepare-rlm-org-build-guide.md)
for sequencing and dependencies, or the [repository map](docs/references/repository-layout.md)
to locate the source files.

## Build and configure an org

Choose the setup path that fits your workstation:

| Path | Guide |
|---|---|
| Containerized toolchain or VS Code / Cursor devcontainer | [Docker environment](docker/README.md) |
| Install tools locally and authenticate | [Local installation](docs/guides/local-installation.md) |
| Maintain or replicate an existing local toolchain | [Developer environment](docs/guides/dev-environment-setup.md) |

Building requires a Salesforce org with Revenue Cloud licenses and appropriate
metadata-deployment permissions; scratch-org creation also requires a Dev Hub on the
release this branch targets (a scratch org takes its Dev Hub's release).
The data-loading toolchain requires **SFDMU v5.6.4 or later**.
See the [complete prerequisites](docs/guides/local-installation.md#prerequisites).

In order:

1. **Set up the workstation** with one of the paths above, then confirm it with
   `cci task run validate_setup` (no org needed).
2. **Get an org.** Either build a scratch org from this repository (log in to a Dev Hub,
   then `cci org scratch ent <alias>`), or connect an org spun from a Trialforce template.
3. **Build it** (scratch org): `cci flow run prepare_rlm_org --org <alias>`, roughly 45 to 75
   minutes for a full configuration [inferred]. A spun org already carries the build; run the
   post-spin checks instead.
4. **Verify it** with [Verify your org](docs/guides/org-operations.md#verify-your-org).
5. **Learn, maintain and extend** with the [skills](#start-with-a-skill),
   the [data plans](docs/guides/data-plans.md) and the [outcome guide](docs/guides/outcome-guide.md).

Steps 2 to 4 are in the [org quick start](docs/guides/org-operations.md#quick-start). For repeatable
builds with progress reporting and resume support, use the [build harness](docs/guides/build-harness.md).

### macOS Environment Setup

Follow the [local installation guide](docs/guides/local-installation.md#macos-environment-setup-homebrew--pyenv--nvm)
for the step-by-step macOS setup.

## Documentation

| Find… | Reference |
|---|---|
| All guides and feature documentation | [Documentation index](docs/index.md) |
| What you can do, by outcome, and which skill to use | [Outcome guide](docs/guides/outcome-guide.md) |
| Starter prompts for your coding agent | [Example prompts](docs/guides/example-prompts.md) |
| Preparing for a partner workshop, with no install | [Partner workshop prep](docs/guides/partner-workshop-prep.md) |
| What changed since the previous release tag | [What's new](docs/guides/whats-new.md) |
| Task names and options | [Generated task reference](.cursor/skills/cci-orchestration/tasks-reference.md) |
| Flow steps and conditions | [Generated flow reference](.cursor/skills/cci-orchestration/flows-reference.md) |
| Feature flags and defaults | [Generated flag reference](.cursor/skills/cci-orchestration/feature-flags.md) |
| MCP servers on a built org (opt-in `mcp` flag, `prepare_mcp` flow) | [MCP integration skill](.cursor/skills/mcp-integration/SKILL.md) |
| Data plans, validation, and dataset READMEs | [Data-plan guide](docs/guides/data-plans.md) |
| Deployment examples and troubleshooting | [Org operations](docs/guides/org-operations.md) |
| What the build does not set up for Release 264 | [Known limitations](docs/guides/known-limitations-264.md) |
| Revenue Cloud API collections | [Postman guide](postman/README.md) |
| Data-model diagrams | [ERD guide](docs/erds/README.md) |
| Hands-on learning | [Enablement exercises](docs/enablement/README.md) |

## Contributing

Contributions go through a fork and a pull request — see
**[CONTRIBUTING.md](CONTRIBUTING.md)** for the full workflow: environment setup,
the validation commands to run before pushing, commit/PR conventions, and how
review rounds are handled.

When contributing to this project:

1. Follow the existing code structure and patterns
2. Document custom tasks in `cumulusci.yml` and create example documentation
3. Test changes with appropriate scratch org configurations
4. Update this README if adding new prerequisites or workflows
5. Add detailed READMEs for new data plans
6. Register new tasks and flows in `cumulusci.yml`

Participation is governed by the [Code of Conduct](CODE_OF_CONDUCT.md). Report
security vulnerabilities privately through the process in
[SECURITY.md](SECURITY.md) — never through a public GitHub issue.

## Branch Information

Branches are named by role, never by release number alone, so nothing about the pattern
changes from one release to the next:

| Branch | Carries | Lifetime |
|---|---|---|
| `main` | The current line. The base for every PR except next-release and patch work (the rows below). | Permanent |
| `preview/<n>` | Release `<n>` before it reaches `main`, opened once preview orgs exist | Until cutover, then merged into `main` by PR and deleted |
| `release/<n>` | Patches for an earlier line, cut from `main` at the cutover that replaced it | Until that release's end of life, then kept as a frozen record |
| `feat/*`, `fix/*`, `chore/*`, `docs/*` | One change each | Until merged |

**At a cutover** to release `<n>`: cut `release/<current>` from `main`, merge `preview/<n>`
into `main` by PR, delete `preview/<n>`, then update this section and the release fields in
`.claude/skill-manifest.yml` (and run `scripts/ai/bump_api_version.py` for the API pins).

**Today** — the only place in the repo that maps a release to a branch:

- **`main`**: Salesforce Release 264 (Winter '27). <!-- release-ref: allow — the one mapping -->
  Its API version is `api_version_active` in `.claude/skill-manifest.yml`.
- **`release/262`** and earlier: frozen records of past GA lines. No release line currently
  takes patches; the retired pre-cutover branches are kept as `archive/<name>` tags.

## Project Governance & Support

- [License](LICENSE.txt) — Apache License, Version 2.0
- [Code of Conduct](CODE_OF_CONDUCT.md) — Salesforce Open Source Community Code of Conduct
- [Contributing](CONTRIBUTING.md) — fork, branch, validate, pull request
- [Security](SECURITY.md) — report vulnerabilities privately, never through a public issue
- [Review Guide](REVIEW.md) — how pull requests are reviewed in this repository

For questions or problems, open an issue or a pull request in this repository.

## License

This project is licensed under the **Apache License, Version 2.0** — see
[`LICENSE.txt`](LICENSE.txt) for the full text.

```
Copyright (c) 2026 Salesforce, Inc.
All rights reserved.
```
