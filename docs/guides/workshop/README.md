# Partner workshop: learn Revenue Cloud with the skills library

A two-day, hands-on workshop for partners. You learn Revenue Cloud by asking an AI
assistant questions grounded in this repository's [skills library](../../../.cursor/skills/README.md),
then checking claims in a Revenue Cloud org built from this repository. Prediction-only
exercises identify the evidence you can check without making changes. Day 1
covers the platform from catalog to invoice. Day 2 starts with fulfilment; its
implementation-planning sessions use materials your facilitator shares separately.

Read the [prep page](../partner-workshop-prep.md) before you come. It covers what to
install, how to use the skills without a checkout, and how to keep your data safe.

## What you get

- **Your own training org,** built from this repository on the release it carries. You
  do not build it. Nobody else works in it, so you can create quotes, orders,
  approvals and amendments. It lasts 14 days. The first thing you do after logging in is
  refresh its decision tables and catalog index ([environment check](block-0-environment-check.md)).
- **The skills library.** Chat-assistant users paste a skill's `SKILL.md` and the files
  it links to. Coding-agent users open a clone of the repository and let the agent find
  the skills ([discovery guide](../agent-skill-discovery.md)).

## The lab loop

Every exercise has the same three steps:

1. **Pick the task.** Each exercise names an outcome.
2. **Ask with a skill.** Each prompt has four parts: the outcome, the skill to use, the
   scope (read only unless the exercise says otherwise) and the proof you expect (cite
   the files; mark anything inferred). See [example prompts](../example-prompts.md).
3. **Verify in the org.** Run one SOQL statement at a time. A claim marked `[inferred]` is a hypothesis until the org
   confirms it. Each exercise gives a click path, a query or both.

## Sessions

| Session | File | Changes your org? |
|---|---|---|
| Environment check | [block-0-environment-check.md](block-0-environment-check.md) | Refreshes lookups and index; one quote |
| Intro: the skills library | [session-skills-library-intro.md](session-skills-library-intro.md) | No |
| Lab 1: Learn the platform | [lab-1-learn-the-platform.md](lab-1-learn-the-platform.md) | No |
| Lab 2: Catalog and pricing | [lab-2-catalog-and-pricing.md](lab-2-catalog-and-pricing.md) | Quotes only |
| Lab 3: Quote to order | [lab-3-quote-to-order.md](lab-3-quote-to-order.md) | Quotes, orders, assets |
| Lab 4: Usage, rating and billing | [lab-4-usage-rating-billing.md](lab-4-usage-rating-billing.md) | Draft invoice |
| Lab 5: Fulfilment and troubleshooting | [lab-5-fulfilment-and-troubleshooting.md](lab-5-fulfilment-and-troubleshooting.md) | Core: one new order; optional T1 edits and restores an isolated price book entry |
| Lab 6 (optional): Advanced lifecycle | [lab-6-advanced-lifecycle.md](lab-6-advanced-lifecycle.md) | Quotes, orders and draft invoices (second org) |

**Already working with Revenue Cloud?** The labs are written for you: each one predicts a
result from the skills, then measures it, and ends with stretches that go into amendments,
approvals, ramps and fulfilment. Keep going afterwards with
[keep-learning.md](keep-learning.md) (14 tracks that follow a deal through its whole
lifecycle) and the [advanced exercise bank](advanced-exercise-bank.md) (41 exercises, each
with the skill to use and what to measure).

Use the [query pack](query-pack.md) for read-only SOQL and reference-org evidence.

### Core path and handoffs

| Pause after | Record before you move on | If blocked |
|---|---|---|
| Block 0 | Fresh decision table, catalog search result, first quote ID → Lab 2 | Pair or use the facilitator’s demonstration |
| Lab 3.2 | Both approval chains complete and custom quote status Approved | Ask the assigned reviewer or facilitator; do not bypass approval |
| Lab 3.3 | Original activated order ID and asset ID → Labs 4 and 5; +2 amendment quote ID for inspection only | Use a facilitator-provided original order for the read-only checks |
| Lab 4.1 | Schedule IDs from the original order → Lab 4.2 | Wait for async creation; if still missing, use a prepared order/schedule/draft set |
| Lab 6.1 (optional) | Activated +1 amendment order ID → Lab 6.4 | Pause; use a facilitator-supplied fixture in the Lab 6 org |

Core exercises are the numbered lab steps. Stretches are optional. Rows marked as
changing your org above are for your assigned training org only; use reads first.
In the shorter Paris Lab 4, skip stretches and use a prepared billing example if
the draft action or schedule creation runs past the timebox.

## Run of show

### Day 1

| Amsterdam | Paris | Session |
|---|---|---|
| 11:00 | 12:00 | Kick-off |
| 11:30 (30 min) | 12:30 (30 min) | Environment check |
| 12:00 (60 min) | 13:00 (30 min) | Intro: the skills library, and a live demo |
| 13:00 | 13:30 | Lunch |
| 13:30 | 14:00 | Lab 1: Learn the platform |
| 14:30 | 15:00 | Lab 2: Catalog and pricing |
| 15:30 | 16:00 | Break |
| 15:45 | 16:15 | Lab 3: Quote to order |
| 16:45–17:45 | 17:15–18:00 | Lab 4 and Day 1 wrap (Paris: 45 min) |

### Day 2 (both cities)

| Time | Session |
|---|---|
| 08:30 | Recap and Lab 5: Fulfilment and troubleshooting |
| 09:30 onward | Implementation planning, train-the-trainer and roadmap input, partner feedback (materials shared separately) |

Lab 6 is optional: a self-paced extension after Lab 5 for attendees who finish early or
already know quote to order. It changes your org (quotes, orders, draft invoices) and never
posts an invoice.

## Rules for the whole workshop

- Ask for **read-only** answers first. Say explicitly when an assistant may change your
  org.
- Work only in your training org. Never paste customer data, credentials or a
  customer's commercial source into an assistant or into the repository.
- If an answer and the org disagree, the org wins. Note the difference: it is a skill gap
  worth reporting in the roadmap session.

## After the workshop

- Re-run any lab on an org you build yourself: see [org operations](../org-operations.md).
- Plan a real project with the [outcome guide](../outcome-guide.md) and the
  [implementation-planning skill](../../../.cursor/skills/implementation-planning/SKILL.md).
- Contribute a skill or a fix: [CONTRIBUTING.md](../../../CONTRIBUTING.md) and the
  [skill-authoring skill](../../../.cursor/skills/skill-authoring/SKILL.md).
