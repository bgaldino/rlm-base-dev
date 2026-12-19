# Partner Workshop Prep: learn Revenue Cloud with the skills library

[Home](../../README.md) · [Documentation index](../index.md)
[Example prompts](example-prompts.md) · [Outcome guide](outcome-guide.md) · [Skill catalog](../../.cursor/skills/README.md)

This page prepares you for a hands-on Revenue Cloud enablement workshop built on the
skills library in this repository. It is a living page: the facilitators keep it
current, so use the link they gave you rather than a saved copy.

You do not need to build an org. The facilitators provide a ready-made training org.
Choose the [browser/UI or connected-agent path](workshop/README.md#choose-a-path).
Both use the same skills and the same live checks; the browser path needs no install.

## What you need

| Need | Detail |
|---|---|
| **Required** | A laptop with a current browser, and access to github.com |
| **Required** | The training org the facilitators provide. You claim it at the start of the workshop with a code they give you; no local install or Dev Hub admin role needed |
| **Recommended** | An AI assistant your employer allows you to use for work (a chat assistant is enough). If you have none, pair with a neighbour |
| **Connected-agent path only** | A full Git checkout (preserve symbolic links), Python with `requests` and `PyYAML`, `sf` CLI and a coding agent. See [agent discovery](agent-skill-discovery.md). Use browser sign-in with the CLI for the assigned org; never show an auth URL or token. |

Your assigned training persona still needs the in-org permissions to refresh lookups,
run queries and use the named lab actions. Ask the facilitator if one is unavailable.

Check before you come: you can sign in to github.com, open this repository in the
browser, and (if you plan to use an assistant) paste text into it.

## What the workshop is

A skill is a plain-markdown guide that makes an AI assistant a safer Revenue Cloud
expert: it tells the assistant which objects, APIs and rules apply, what to verify,
and what not to touch. The library covers planning and building across the product.

In the labs you work the same way each time:

1. **Pick the task**, such as "explain how list price becomes net price".
2. **Ask the assistant with a skill.** Give it the skill's `SKILL.md` (or let your
   agent discover it) and a prompt with the four parts from
   [Example prompts](example-prompts.md#a-good-prompt-has-four-parts): outcome,
   skill, scope and proof. Use read-only scope unless the exercise names a write.
3. **Verify in the org.** Open the training org's UI and confirm what the answer says.
   The skill is a guide; the org is the evidence. Run one SOQL statement at a time.

The facilitator demonstrates the same quote fixture two ways: a scoped harness plan
and run, or entering it in Salesforce. With a connected agent, check the exact org
and account before approving a write. If you are browser-only, paste the skill, do
the clicks yourself and record the same evidence. Neither path bypasses approvals
or posts invoices.

## Using the skills without a checkout

Skills live in [`.cursor/skills/`](../../.cursor/skills/README.md). Each skill is one
folder with a `SKILL.md` and linked sub-files, readable on GitHub.

- Find the right skill in the [skill catalog](../../.cursor/skills/README.md) or the
  [outcome guide](outcome-guide.md).
- With a chat assistant: open the `SKILL.md` on GitHub, copy its text into the
  conversation, then ask your question. A pasted skill gives a partial answer: skills
  link to sub-files, data and scripts elsewhere in the repository. Ask the assistant to
  say which linked file it would need, then paste that file too.
  A coding agent with the full repository open does not have this limit.
- With a coding agent, without a clone: install the skills with the zip from a
  `skills-v<version>` release on the repository's Releases page (nothing to install
  first; if no release is listed yet, use another route), `npx skills add bgaldino/rlm-base-dev` (needs Node 22.20 or later),
  or, in Claude Code, the plugin. The [discovery guide](agent-skill-discovery.md)
  gives the exact lines and says what has been verified; the zip and
  `npx skills add` routes have not yet been tried in any client. A skills-only
  install has the skill files but not the repository's scripts and data: read those
  at `https://github.com/bgaldino/rlm-base-dev/tree/main/`, and ask the facilitators
  before relying on a skill that runs a script.
- With a coding agent and the full repository: clone it, open its root, and use the
  [discovery guide](agent-skill-discovery.md) for each client. The connected-agent
  path needs this.

## Skills the labs use

| Area | Skills |
|---|---|
| Learn the platform | [revenue-cloud-data-model](../../.cursor/skills/revenue-cloud-data-model/SKILL.md), [revenue-cloud-docs](../../.cursor/skills/revenue-cloud-docs/SKILL.md), [pricing-procedures](../../.cursor/skills/pricing-procedures/SKILL.md) |
| Catalog and pricing | [product-catalog-modeling](../../.cursor/skills/product-catalog-modeling/SKILL.md), [pricing-setup](../../.cursor/skills/pricing-setup/SKILL.md), [decision-tables](../../.cursor/skills/decision-tables/SKILL.md), [constraint-models](../../.cursor/skills/constraint-models/SKILL.md) |
| Create a repeatable test transaction | [transaction data harness](../../.cursor/skills/txn-data-harness/SKILL.md) and the [workshop fixture](workshop/README.md#plan-and-run-a-harness-fixture) |
| Quote to order, and change | [transaction-line-editor](../../.cursor/skills/transaction-line-editor/SKILL.md), [ramped-quotes](../../.cursor/skills/ramped-quotes/SKILL.md), [advanced-approvals](../../.cursor/skills/advanced-approvals/SKILL.md), [asset-lifecycle-changes](../../.cursor/skills/asset-lifecycle-changes/SKILL.md) |
| Usage, rating and billing | [usage-consumption](../../.cursor/skills/usage-consumption/SKILL.md), [rate-management](../../.cursor/skills/rate-management/SKILL.md), [billing-setup](../../.cursor/skills/billing-setup/SKILL.md), [billing-operations](../../.cursor/skills/billing-operations/SKILL.md) |
| Fulfillment and troubleshooting | [dro-plans](../../.cursor/skills/dro-plans/SKILL.md), [troubleshooting](../../.cursor/skills/troubleshooting/SKILL.md) |
| Planning an implementation | [implementation-planning](../../.cursor/skills/implementation-planning/SKILL.md) |
| Contributing to the library | [skill-authoring](../../.cursor/skills/skill-authoring/SKILL.md), [CONTRIBUTING](../../CONTRIBUTING.md) |

You do not need to read them beforehand. Skim the [outcome guide](outcome-guide.md)
if you want a feel for what the library covers.

## Try it before you come

These prompts need no org. Run one in your assistant with the skill text pasted in,
and paste a linked file if the assistant asks for it.

```text
Use the revenue-cloud-data-model skill. Which objects hold a quote line, an asset
and a billing schedule, and how are they related? Cite the skill sections you used,
mark anything you inferred, and tell me which linked file you would need to be sure.
Do not change any files.
```

```text
Use the implementation-planning skill. Without any source document yet, list the
intake questions you would ask a customer before planning a Revenue Cloud
implementation, and say what each answer decides. Cite the skill sections you used
and mark anything you inferred. Do not change any files.
```

More starters are in [Example prompts](example-prompts.md).

## Bring

- A scenario from your own practice, such as a pricing rule, a bundle or a renewal
  policy, that you would like to plan with the skills. Generalize it first: remove
  customer names, prices and contract values. The workshop builds a plan from
  material like this.
- Questions about where the skills are thin. The library grows from partner input,
  and the workshop includes time to say what you would add.

## Keep your data safe

- Work only in the training org during the workshop; do not paste customer data or
  credentials into an assistant.
- Skills that describe product behavior mark claims with their source (`[Help: …]`,
  `[Repo: …]`, `[Measured: …]`, `[Platform behaviour, traced]`, `[inferred]`). Ask for
  the tags and treat anything marked `[inferred]` as a hypothesis to verify.
  Operational skills, such as troubleshooting, may not tag claims; ask what the
  answer is based on.
- Ask for read-only answers first. Say explicitly when an assistant may change an org.
