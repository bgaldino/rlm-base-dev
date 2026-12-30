# Example Prompts: getting started with your coding agent

[Home](../../README.md) · [Documentation index](../index.md)
[Outcome guide](outcome-guide.md) · [Skill catalog](../../skills/README.md)

Copy a prompt, change the parts in angle brackets, and give it to a coding agent that
has the skills. Most prompts name the skill so the agent reads the right guide first.
Find your outcome in the [outcome guide](outcome-guide.md) if none of these fit.

## Before you start

1. Get the skills into your agent. You can start with no clone and no build tools: the
   [install guide](agent-skill-discovery.md) has the routes, and each skill's Needs line
   says what its steps ask for.
2. Each section below says what it needs under its heading. The sections go from least
   setup to most: the skill files only, then the repository's files, then a signed-in
   org, then the build toolchain. Start at the top. The first prompt tells you how far
   your setup reaches.
3. Before a prompt that touches an org, know which org the agent may read or change,
   and say so in the prompt.

## A good prompt has four parts

| Part | Example |
|---|---|
| **Outcome** | "Explain how an invoice run differs from an on-demand invoice" |
| **Skill** | "Use the billing-operations skill" |
| **Scope** | "Read only. Do not change an org or any file." |
| **Proof** | "Cite the files you used and mark anything you inferred" |

The proof line matters most. Skills that describe product behavior tag claims with their
source, such as `[Help: <article>]`, `[Repo: <path>]`, `[Measured: <date or row>]`,
`[Platform behaviour, traced]` or `[inferred]` (the
[outcome guide](outcome-guide.md#how-to-use-this-guide) explains each); asking for the
tags keeps the answer honest. Operational skills (builds, data loading, toolchain) may
not tag claims; for those, ask the agent to say what it ran or read.

## First prompts: no org needed

Needs: the skill files only (`knowledge`). No org, no Salesforce CLI, no clone. With a
skills-only install a skill can name a file that is not on your machine (a Help page, a
script); the agent can read it on GitHub, as
[Files outside a skill](agent-skill-discovery.md#files-outside-a-skill) describes.

**See what your setup can run**

```text
Use the setup-tiers skill. What can I do here? Tell me which setups I have, which
skills I can use fully, which only for reading and planning, and the one next step
for each setup I lack. Do not install anything or sign in.
```

**Find the right skill**

```text
Look through the skills you have (in a clone, read AGENTS.md and the skill catalog in
skills/README.md). I want to <describe your goal in one sentence>. Which skill
covers it, which other skills does it hand off to, and what does its Needs line say I
need before I start? Do not change any files.
```

**Learn the data model**

```text
Use the revenue-cloud-data-model skill. Which objects hold <a quote line / an asset /
a billing schedule>, how are they related, and what SOQL would list <the records I
care about>? Cite the files you used.
```

**Check a claim against the documentation**

```text
Use the revenue-cloud-docs skill. A colleague says "<the claim>". Find the Help
article that supports or contradicts it, quote the relevant sentence, and say whether
the claim holds for the release this repository carries.
```

**Understand how a feature fits together**

```text
Use the pricing-procedures skill. In plain language, explain how a list price becomes
a net price on a quote line: which elements run, in what order, and where a discount
is applied. Mark anything you inferred rather than read.
```

## Plan a design: no org needed

Needs: the skill files only (`knowledge`).

**Plan a build from a customer's source**

```text
Use the implementation-planning skill. The source is <a quoting spreadsheet / a price
list export / an RFP> in <path>. Inventory it, map each concept to Revenue Cloud, and
for each rule say whether a repo skill, the Help snapshot or a live org settles it.
Give me the intake questions I still need answered, golden tests from the source's own
worked examples, a build order with phases, and which skills each phase reads. Do not
change any files or touch an org. Mark anything you inferred.
```

**Model a product catalog**

```text
Use the product-catalog-modeling skill. I sell <a software subscription with optional
add-ons and a one-time setup service>. Propose a catalog: what is a product, an
attribute and a component, whether the bundle is static or configurable, and which
selling models apply. List the decisions I still need to make.
```

**Decide how lines are billed**

```text
Use the billing-setup skill. My subscription is sold for <a 12-month term> and the
customer wants to be invoiced <monthly>. What do I need to set so the line is
accepted and billed that way, and what happens if I leave it out?
```

**Choose billing operations**

```text
Use the billing-operations and billing-payments skills. List the choices I make on the operate side after
setup: how invoices are generated, how tax is calculated, how payments are applied,
and how credits and write-offs work. For each, say what to query to confirm it.
```

**Plan usage and rating**

```text
Use the usage-consumption skill (usage-setup.md) and the rate-management skill. I
charge <per unit with volume tiers and a monthly commitment>. Which records do I need
for resources, units, grants and commitments, and which rate card and entries model
the tiers? Show the order to create them in.
```

**Design order fulfillment**

```text
Use the dro-plans skill. For <a bundle with a software line and a setup service>,
propose how the order decomposes into fulfillment items, which step groups and steps
apply, and their dependencies. Say which records are configuration and which DRO
generates at runtime. Mark what needs a check on the target org. Do not load anything
or touch an org.
```

**Design sign-off for quotes**

```text
Use the advanced-approvals skill. Our sign-off matrix is <discount over X needs a
manager, over Y needs finance>. Map it to an approval workflow with its levels and
conditions, say what the shipped quote approval already covers, and list what to test
for submit, review, recall and rejection. Cite the files you used and mark anything
inferred. Do not change any files or touch an org.
```

**Plan negotiation rounds**

```text
Use the quote-negotiation-rounds skill. A deal has <three pricing rounds and one
internal what-if round>. Explain how to clone a quote into a round, what carries over,
what a clone does to approval status, and which round syncs to the opportunity and
becomes the order. Mark anything not measured. Do not change any files or touch an
org.
```

## Work in this repository: no org needed

Needs: the repository's files and Python, so a clone (a Claude Code or Codex plugin install also
carries the files, for reading). No org. The toolchain audit reports on the build
toolchain (`build`) whether or not you have it.

**Review a data plan**

```text
Use the sfdmu-data-plans skill. Review the plan in <datasets/sfdmu/... directory> for
SFDMU v5 compliance and idempotency. Run the validator the skill names, and list any
finding with the file and line. Do not change the plan.
```

**Check your setup**

```text
Use the toolchain skill. Audit my local toolchain against what this repository
requires, and tell me what is missing or out of date. Report only; do not install
anything.
```

**Find where something lives**

```text
Read docs/references/repository-layout.md. Where would I add <a new decision table /
a new data plan / a flexipage change>, and which skill describes the steps? Do not
change any files.
```

## Workshop prompt: create one fixture, then prove it

Needs, for the connected agent: the Salesforce CLI signed in to the training org,
Python with `requests` and `PyYAML`, and the repository's files from a plugin install
or a clone (`workstation`). The browser version below needs only
a chat assistant and the org's UI.

Use the [workshop's single-quote recipe](workshop/README.md#plan-and-run-a-harness-fixture).
With a connected agent:

```text
Outcome: Prepare a one-line quote to test the Discount and Finance approval chains.
Skill: Read txn-data-harness and its command-recipes.md. Then use advanced-approvals to
predict what Net 60 and a 20% line discount will do.
Scope: First plan only, in <your sf alias> on the Infinitech account.
One Term Annual USD QB-GEN-AI-LIC line, quantity 10, 20% discount, stop at
quote_placed. Show the plan and wait for approval before any write.
Proof: After the approved run, inspect its exact manifest and verify the quote ID,
selling model, quantity and priced line in Salesforce. Stop before approvals or
orders. Tell me which checks still belong in the UI.
```

With a browser and a chat assistant, paste the relevant
[Advanced Approvals skill](../../skills/advanced-approvals/SKILL.md).
Ask the assistant to predict both chains and give you the click path and evidence
to capture without making any writes. Create the same quote in the UI and use the
[Lab 3 checks](workshop/lab-3-quote-to-order.md#32-advanced-approvals-discount-plus-payment-terms-18-min).

## With an org connected

Needs: the Salesforce CLI signed in to the org, plus Python and the repository's files
(from a plugin install or a clone) when the skill runs a script; all three together are
the workstation setup (`workstation`). An
org you were given is enough: nothing here builds one. To sign in, see
[Connect an org you were given](org-operations.md#connect-an-org-you-were-given). Where
a skill's own Needs line asks for the build toolchain for a step (promotions, decision-tables, pricing-procedures and pricing-debug do), ask
the agent to stop at that step and tell you.

State the org and what the agent may change. Use a scratch or sandbox org first.

**Start from the repository's link**, with nothing installed and no clone: use the prompt in the README's
[Set up with your agent](../../README.md#set-up-with-your-agent).

**Connect your org** (you do not need the setup above for this one: it signs in, and may install the Salesforce CLI, Python or this library after asking)

```text
Use the setup skill to connect my org at <your org's URL>. Tell me what you find first,
ask before you install anything, and stay read-only.
```

**Prove a quote reaches an invoice**

```text
Use the txn-data-harness skill on <my scratch org>. Plan a smoke run that takes one
quote to an order, activation and an invoice. List what it will create, run it only
after I confirm, then verify the result with the queries the skill gives.
```

**Explain a price that looks wrong**

```text
Use the pricing-debug and decision-tables skills on <my org>. Quote line <name>
shows a price that does not match the price book. Check whether a lookup is stale,
read-only first. Tell me what you found before you refresh or change anything.
```

**Read back collections**

```text
Use the collections skill on <my org>. Read only: list collection plans and their plan
items, promises to pay and disputes for <an account>. Tell me when a read was refused
rather than empty, and which Status picklist values are missing on this build. Cite
the files you used and mark anything inferred. Do not change any data or permissions.
```

**Apply a promotion to a quote line**

```text
Use the promotions skill on <my org>. Read the runbook and check the org prerequisites
first, and list which quote lines can match a promotion. Then show me the promotion
definition, the verify query you would use, and every org change the setup makes
(settings, context, rule library, promotion). Change the org only when I say go; if I
do, create, activate and apply the promotion to <quote>, verify with the query, and
tell me how to revert it and what the revert leaves in place.
```

**Refresh decision tables without the repository**

```text
Use the headless-org-operations skill. My runner has no checkout of this repository
and will paste anonymous Apex into <my org>. Give me a self-contained snippet that
discovers the Active decision tables at run time and queues a refresh, plus a
separate verify snippet to run after a wait. Run only the discovery snippet first, on
one org, and show me its output; do not run the refresh or verify snippet until I
confirm. Explain what each logs and cite the skill sections you used.
```

**Test an amendment or renewal**

```text
Use the asset-lifecycle-changes skill on <my org>. Take asset <name>, amend it by
<removing two units>, and follow the change through reprice, order, activation and
the asset. Report what the skill says to expect, what you measured, and any
difference.
```

## Prepare a demo or workshop: org needed

Needs: the Salesforce CLI signed in to the org, Python and the repository's files
(`workstation`). Replaying and templating a workshop clone with df-workshop-setup also
needs the build toolchain (`build`); its read-only steps do not.

```text
Use the qb-demo-script skill to generate the demo walkthrough for the release this
repository carries. Then list the setup steps I need on the org before I present, and
which of them need a live check.
```

```text
Use the df-workshop-setup skill. I have a clone that should be workshop-ready. List
what to capture, what to replay and how to verify it before it is templated. Read
only until I confirm.
```

## Build an org

Needs: a clone of this repository with the build toolchain, CumulusCI and SFDMU
(`build`): [local installation](local-installation.md), or the
[Docker image](../../docker/README.md). This is the advanced path. Skip it if you work in
an org somebody else built.

**Build an org**

```text
Use the build-harness skill. I want to build a scratch org with the default
Revenue Cloud flow. Show me the commands and the feature flags I should consider
before I run anything, and wait for my go before you run a task that changes the org.
```

**Fix a failed build**

```text
Use the troubleshooting skill. This build step failed: <paste the error>. Match it to
a known cause, tell me how you reached that conclusion, and propose the fix. Do not
re-run the build until I agree.
```

## Tips for better answers

- **Give the release and the org.** Behavior differs between releases, and a live org
  is the final word.
- **Ask for read-only first.** In the workshop, stay read only unless the exercise
  names a write. Run one SOQL statement at a time. No approved assistant? Pair up
  or use the [skills intro’s browser walkthrough](workshop/session-skills-library-intro.md).
- **Ask what is inferred.** Settle inferred or "not measured" items on an org before
  you commit to them.
- **Say what you already know.** "I have already loaded the catalog" saves the agent
  from redoing it.
- **One outcome per prompt.** For a long journey, take the steps in the
  [outcome guide's common journeys](outcome-guide.md#common-journeys) one at a time.
- **Use your own values.** Prompts here use placeholders. Replace them with your
  scenario, and keep customer names and private values out of anything you commit.
