# Revenue Cloud Skills Library

**Skills, implementation patterns, and tools from Revenue Cloud Base Foundations.**

Give your coding agent Revenue Cloud knowledge, implementation patterns, and tools
to build, configure, and maintain Salesforce environments. The library brings
together skills grounded in documentation, metadata, and code, supported by
deployment automation and example datasets.

**[Set up with your agent](#set-up-with-your-agent)** ·
**[Start here](#start-here)** ·
**[Browse the skills](skills/README.md)** ·
**[Explore the documentation](docs/index.md)** ·
**[Build an environment](#build-and-configure-an-org)**

**Which release this branch carries:** see [branch information](#branch-information) before
choosing an org or release.

## Set up with your agent

You can start from the link alone, with no clone. Open your coding agent and paste:

```text
Help me set up https://github.com/bgaldino/rlm-base-dev. Read its README first, ask me
before you install anything, and stay read-only in my org.
```

**For an agent that was given only the link:**

1. **When to install nothing.** You have no shell, or you run in the cloud and not on the person's
   computer: read and plan from the skills here. The computer is managed by the person's company
   (ask): follow step 2 of the [`setup` skill](skills/setup/SKILL.md) from here.
2. **Working folder.** If the session has none, ask the person which folder to use. The
   scripts write their files there, so not a temporary folder.
3. **Get the library, after a yes.** In Claude Code or Codex, install the plugin. In another
   client, `npx skills add` brings the skill files, without the scripts many skills run. Clone only
   to build orgs, or when such a client needs the scripts. What to tell the
   person first, and the commands or where they are:
   [the plugin](skills/setup/references/installs.md#this-librarys-plugin),
   [another client](skills/setup/references/installs.md#this-library-in-another-client).
4. **Read `skills/setup/SKILL.md` in the new copy and follow it.** Open it as a file: a skill
   installed during a session is not in that session's list yet. With no new copy (a no, or no Git),
   follow it from here. Its section
   [Starting from only a link](skills/setup/SKILL.md#starting-from-only-a-link) has the details.

## Start here

**You were given an org** (a workshop, a demo org, day-to-day work on an org somebody
else built): you can start with no clone and no build tools. What you can then run depends
on the skill: each one's "Needs" line says what its steps ask for, and some steps (loading
data, running a build task) still need a clone with the build toolchain.

1. [Install the skills](#install-the-skills) in your coding agent.
2. If you have the Salesforce CLI and are not signed in to the org yet:
   `sf org login web --alias <sf-alias> --instance-url <your org's URL>`.
   If you do not have the CLI, or want to be walked through it, ask your agent to use the
   [`setup` skill](skills/setup/SKILL.md): it installs only what is missing, asks first, and
   connects the org.
   An org spun from a template also needs a one-time refresh of its decision tables and
   search index. Ask whoever gave you the org whether it was done. If it was not, you do
   not need the build toolchain for it: on a build with `utils` on (the default) it can be done from inside the org
   ([the routes](docs/guides/org-operations.md#use-an-org-spun-from-a-trialforce-template)).
3. Ask your agent **"What can I do here?"** The
   [setup-tiers skill](skills/setup-tiers/SKILL.md) checks what your setup has
   and says which skills you can run and what the rest would take.
4. [Give it a task](#start-with-a-skill).

**You want to build an org:** go to [Build and configure an org](#build-and-configure-an-org).

## Install the skills

You do not need to clone this repository to use the skills. In Claude Code, add the plugin:
`claude plugin marketplace add bgaldino/rlm-base-dev`, then
`claude plugin install revenue-cloud-foundations@rlm-base` (the installed copy is large; Codex
has the same plugin, and the guide gives its commands). In any client,
`npx skills add bgaldino/rlm-base-dev` (needs Git and Node.js; the guide gives the version) installs the skill files alone,
as does the skills zip from a `skills-v<version>` release on the
[Releases page](https://github.com/bgaldino/rlm-base-dev/releases) once one is listed. The zip
has been tried in Claude Code, Codex and GitHub Copilot; the installer in a clean container, where
the GitHub Copilot CLI listed every skill, and per project, where Claude Code and Codex did. Those runs predate the skills' move to `skills/`. Every route, its details and
what has been checked since are in the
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
Read AGENTS.md and the skill catalog in skills/README.md.
Choose the relevant skill, then use the repository's references to explain
how products, pricing, and usage grants relate. Cite the files you use.
```

The skills are Markdown guides that any coding agent with file access can read. They
live under `skills/`, one folder per skill. Native skill discovery varies by
tool ([setup and verified clients](docs/guides/agent-skill-discovery.md)). In a clone,
[AGENTS.md](AGENTS.md) provides the shared project instructions and safety rules.

You can read and plan from the skills without connecting a Salesforce org. A skill's
steps often name scripts, datasets and references outside its own folder: the zip and
the installer do not carry those, the plugin and a clone do.

| I want to… | Start here |
|---|---|
| Plan a build from a customer's quoting spreadsheet, price list or RFP before anything is built | [Implementation planning](skills/implementation-planning/SKILL.md) · [Overlay pack](skills/overlay-pack/SKILL.md) |
| Understand Revenue Cloud objects and relationships | [Data model](skills/revenue-cloud-data-model/SKILL.md) |
| Build integrations and work with Revenue Cloud APIs | [Business APIs](skills/rlm-business-apis/SKILL.md) |
| Turn commercial offerings into a product catalog, then load it | [Product catalog modeling](skills/product-catalog-modeling/SKILL.md) · [Product catalog loading](skills/product-catalog-loading/SKILL.md) · [Constraint models](skills/constraint-models/SKILL.md) |
| Set up pricing and control how a price is calculated | [Pricing setup](skills/pricing-setup/SKILL.md) · [Pricing procedures](skills/pricing-procedures/SKILL.md) · [Pricing wiring](skills/pricing-wiring/SKILL.md) (this repository's build order) |
| Find out why a price is wrong | [Pricing debug](skills/pricing-debug/SKILL.md) |
| Edit procedures or fix a stale lookup | [Expression sets](skills/expression-sets/SKILL.md) · [Decision tables](skills/decision-tables/SKILL.md) |
| Extend context definitions and mappings | [Context Service](skills/context-service/SKILL.md) |
| Configure quotes, ramps, approvals and negotiation rounds | [Line editor](skills/transaction-line-editor/SKILL.md) · [Ramped quotes](skills/ramped-quotes/SKILL.md) · [Advanced approvals](skills/advanced-approvals/SKILL.md) · [Negotiation rounds](skills/quote-negotiation-rounds/SKILL.md) |
| Decide how lines are billed, then run and verify billing | [Billing setup](skills/billing-setup/SKILL.md) · [Billing operations](skills/billing-operations/SKILL.md) · [Billing payments](skills/billing-payments/SKILL.md) |
| Set up usage and rates, then build and verify a consumption scenario | [Usage setup](skills/usage-consumption/references/usage-setup.md) · [Rate management](skills/rate-management/SKILL.md) · [Usage and consumption](skills/usage-consumption/SKILL.md) |
| Set up collections and read back plans, promises and disputes | [Collections](skills/collections/SKILL.md) |
| Apply a Unified Promotion to a quote line on an existing org (manual runbook, not in a default build) | [Promotions](skills/promotions/SKILL.md) |
| Design and load order fulfillment (DRO) | [DRO plans](skills/dro-plans/SKILL.md) |
| Follow an asset through amend, cancel and renew | [Asset lifecycle changes](skills/asset-lifecycle-changes/SKILL.md) · [Renewal assets](skills/renewal-asset-creation/SKILL.md) |
| Create document templates and data mappings | [Document generation](skills/document-generation/SKILL.md) |
| Set up or troubleshoot Contracts (CLM) | [Salesforce Contracts](skills/salesforce-contracts/SKILL.md) |
| Author or review SFDMU data plans | [SFDMU data plans](skills/sfdmu-data-plans/SKILL.md) |
| Write or review Apex and Lightning web components | [Apex authoring](skills/apex-authoring/SKILL.md) · [LWC authoring](skills/lwc-authoring/SKILL.md) |
| Prepare a demo walkthrough or a hands-on workshop clone | [QB demo script](skills/qb-demo-script/SKILL.md) · [DF workshop setup](skills/df-workshop-setup/SKILL.md) |
| Operate a built org from a runner with no checkout of this repository | [Headless org operations](skills/headless-org-operations/SKILL.md) |
| Generate transaction data for a demo or test | [Transaction data harness](skills/txn-data-harness/SKILL.md) |
| Diagnose a build or deployment problem | [Troubleshooting](skills/troubleshooting/SKILL.md) |

New here? Copy a starter from the **[example prompts](docs/guides/example-prompts.md)**.
Preparing for a partner workshop, using a chat assistant with pasted skills? Start with the
**[partner workshop prep guide](docs/guides/partner-workshop-prep.md)**.
For more outcomes, including the order to chain skills in, see the
**[outcome guide](docs/guides/outcome-guide.md)**. The agent's own router is the
**[complete skill catalog](skills/README.md)**.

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
[skill catalog](skills/README.md).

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
| Optional isolated scratch builds, one at a time or in parallel | [Isolated Docker builds](docs/guides/isolated-docker-builds.md) |
| Install tools locally and authenticate | [Local installation](docs/guides/local-installation.md) |
| Maintain or replicate an existing local toolchain | [Developer environment](docs/guides/dev-environment-setup.md) |

Building requires a Salesforce org with Revenue Cloud licenses and appropriate
metadata-deployment permissions; scratch-org creation also requires a Dev Hub on the
release this branch targets (a scratch org takes its Dev Hub's release).
The data-loading toolchain requires **SFDMU v5.6.4 or later**.
See the [complete prerequisites](docs/guides/local-installation.md#prerequisites).

In order:

1. **Set up the workstation** with one of the paths above, then confirm it with
   `cci task run validate_setup -o auto_fix_ui true` (no org needed; it also creates the
   [Playwright environment](docs/guides/local-installation.md#playwright-for-the-browser-setup-steps), a required part of setup).
2. **Get an org.** Either log in to a Dev Hub, so that step 3 can create a scratch org, or
   connect an org spun from a Trialforce template.
3. **Build it** (scratch org). From the root of your clone, run the
   [build harness](docs/guides/build-harness.md#before-the-first-build):

   ```bash
   python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
   ```

   Its Python needs PyYAML: use `.venv/bin/python` for `python` if yours lacks it.
   It creates the scratch org and builds it, about 35 to 55 minutes when no step has to be run
   again [Measured: 2026-10 to 2026-12, 264, harness builds]. It records each step and can
   `resume` a failed or interrupted build. The org
   lasts [one day](docs/guides/org-operations.md#create-a-scratch-org) unless you raise `days`.

   To use plain CumulusCI instead, register the org with `cci org scratch ent <alias>`, then run
   `cci flow run prepare_rlm_org --org <alias>`, which creates the org and builds it. That run
   can't resume: after a failure it starts again from the first step.

   A spun org already carries the build; run the post-spin checks instead.
4. **Verify it** with [Verify your org](docs/guides/org-operations.md#verify-your-org).
5. **Learn, maintain and extend** with the [skills](#start-with-a-skill),
   the [data plans](docs/guides/data-plans.md) and the [outcome guide](docs/guides/outcome-guide.md).

Steps 2 to 4 are in the [org quick start](docs/guides/org-operations.md#quick-start). The other
harness scenarios, resuming and reports are in the [build harness guide](docs/guides/build-harness.md).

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
| Task names and options | [Generated task reference](skills/cci-orchestration/references/tasks-reference.md) |
| Flow steps and conditions | [Generated flow reference](skills/cci-orchestration/references/flows-reference.md) |
| Feature flags and defaults | [Generated flag reference](skills/cci-orchestration/references/feature-flags.md) |
| MCP servers on a built org (opt-in `mcp` flag, `prepare_mcp` flow) | [MCP integration skill](skills/mcp-integration/SKILL.md) |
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
