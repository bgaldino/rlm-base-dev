# Partner workshop: learn Revenue Cloud with the skills library

A two-day, hands-on workshop for partners. Use the
[skills library](../../../skills/README.md) to investigate and run a Revenue Cloud
deal, then prove what happened in a training org built from this repository. The skills
help you predict, create a repeatable fixture, trace what the platform did and explain
where the evidence disagrees. Prediction-only exercises stop before any writes. Day 1
covers the platform from catalog to invoice. Day 2 starts with fulfilment; its
implementation-planning sessions use a workbook your facilitator shares separately; set
up the folder the plan is written to with [planning-setup.md](planning-setup.md) first.

Read the [prep page](../partner-workshop-prep.md) before you come. It covers what to
install, how to use the skills without a checkout, and how to keep your data safe.

## What you get

- **Your own training org,** built from this repository on the release it carries. You
  do not build it. Nobody else works in it, so you can create quotes, orders,
  approvals and amendments. It lasts 14 days. The first thing you do after logging in is
  refresh its decision tables and catalog index ([environment check](block-0-environment-check.md)).
- **The skills library.** Chat-assistant users paste a skill's `SKILL.md` and the files
  it links to. Coding-agent users install the skills without cloning the repository
  ([discovery guide](../agent-skill-discovery.md)) and let the agent find them.

## The deal you will follow

You sell a configurable QuantumBit solution to Infinitech and explain how the buyer's
choices affect price, approval, fulfilment and billing. The large bundle is the catalog
and fulfilment case; a smaller 10-license quote makes the approval and billing chain
easy to trace. Do not mix the record IDs for those two cases.

| Milestone | What the skill helps you do | Live proof |
|---|---|---|
| Labs 1–2: model and price the deal | Trace a pricing input; predict the adjustment order and configurator response | Procedure and quote mapping names, price waterfall or line prices, and a saved configuration |
| Lab 3: quote and approve | Generate or enter a one-line fixture; predict the two approval chains; reason about the first amendment | The exact quote and both decisions, then original order, asset and a separate +2 quote |
| Lab 4: explain the bill | Trace the approved order or reproduce a separate fixture from a manifest | The exact order item, schedule and matching Draft invoice line |
| Labs 5–6: diagnose and change | Predict a fulfilment plan or a lifecycle delta; explain any mismatch | Runtime steps and dependencies, or the amendment's quote, order, asset periods and billing |

## Choose a path

Start the same way on either path. None of these steps needs a clone or a build tool.

1. **Get the skills.** Paste them into a chat assistant from each lab's **Paste** box, or
   install them in your coding agent with a route that needs no clone
   ([discovery guide](../agent-skill-discovery.md)).
2. **Sign in to the org you were given,** in the browser
   ([environment check](block-0-environment-check.md)).
3. **Find out what your setup can run.** Ask your agent to use the
   [`setup-tiers`](../../../skills/setup-tiers/SKILL.md) skill, or do its [hand check](../../../skills/setup-tiers/SKILL.md#hand-checks-when-python-is-not-available). Chat-assistant users
   can skip this step.

Then choose how you work in the labs. If you are unsure, start with Browser/UI: it needs
nothing beyond the skills and a browser. The words in backticks below, such as
`knowledge` and `workstation`, are door labels: they say what a setup needs. The
[four doors](../agent-skill-discovery.md#four-doors-what-each-setup-can-do) section defines them.

- **Browser/UI** (needs only the skill files, `knowledge`): Use a chat assistant with the
  files in each **Paste** box, or a coding agent with the skills installed, then
  create and inspect records in Salesforce. A chat assistant needs no local setup. If you have no
  approved assistant, pair up or use the facilitator's prediction and evidence.
- **Connected agent** (needs the Salesforce CLI signed in to your assigned org, Python and
  the repository's files from a plugin install or a clone, `workstation`): Authenticate the
  Salesforce CLI to your assigned disposable workshop org
  with the `sf org login web` step in
  [org operations](../org-operations.md#use-an-org-spun-from-a-trialforce-template); the
  rest of that section needs the build toolchain and is not for attendees. Discover and read the
  same skills, then use an approved harness scenario to create a fixture where a lab
  offers one. Use the UI for hands-on configure/save/reopen, real approval decisions
  and other actions not covered by the named harness stage. You can switch to the UI
  at any checkpoint; first check that the agent did not already create the record.

The two paths have the same finish line: verify the exact records in the live org,
not just the assistant's answer or the harness exit code. Record the path, the SKU,
selling model, predicted result, observed result and any discrepancy. For a harness
run, also record the run ID; for UI work, capture the same Salesforce IDs from the
record pages. Keep IDs and manifests in your private workshop notes.

Facilitators, and attendees who want to build an org of their own, need more: a clone
with the build toolchain (`build`), set up in [local installation](../local-installation.md),
or the Docker image ([docker/README.md](../../../docker/README.md)). Builds run from a
regular clone, not a git worktree
([build-harness](../../../skills/build-harness/SKILL.md)). No lab step needs the
build toolchain or Docker.

Windows attendees who want a connected setup without installing the Salesforce CLI can
use the [Docker path](docker-path-for-windows.md) (a draft, not yet tried on Windows) to
connect the org and run read-only checks. It is optional, and it is not for builds.

## The lab loop

Every exercise follows this pattern:

1. **Pick the task.** Each exercise names an outcome.
2. **Ask with a skill.** Each prompt has four parts: the outcome, the skill to use, the
   scope (read only unless the exercise says otherwise) and the proof you expect (cite
   the files; mark anything inferred). See [example prompts](../example-prompts.md).
3. **Decide, then act.** Keep reads and writes separate. For a harness fixture,
   plan first, then approve the explicit org, account, product, count and stop stage.
   For manual actions, the attendee does the named step in the same training scope.
4. **Verify and explain.** Run one SOQL statement at a time. Use the real record ID,
   compare the prediction to the result, and mark anything unresolved. A claim marked
   `[inferred]` is a hypothesis until the org confirms it.

## Sessions

| Session | File | Changes your org? |
|---|---|---|
| Environment check | [block-0-environment-check.md](block-0-environment-check.md) | Refreshes lookups and index; one quote |
| Intro: the skills library | [session-skills-library-intro.md](session-skills-library-intro.md) | No |
| Lab 1: Learn the platform | [lab-1-learn-the-platform.md](lab-1-learn-the-platform.md) | No |
| Lab 2: Catalog and pricing | [lab-2-catalog-and-pricing.md](lab-2-catalog-and-pricing.md) | Quotes only |
| Lab 3: Quote to order | [lab-3-quote-to-order.md](lab-3-quote-to-order.md) | Quotes, orders, assets |
| Lab 4: Usage, rating and billing | [lab-4-usage-rating-billing.md](lab-4-usage-rating-billing.md) | Draft invoice (optional demo: quote, order and draft on Infinitech) |
| Lab 5: Fulfilment and troubleshooting | [lab-5-fulfilment-and-troubleshooting.md](lab-5-fulfilment-and-troubleshooting.md) | Core: one new order; optional T1 edits and restores an isolated price book entry |
| Lab 6 (optional): Advanced lifecycle | [lab-6-advanced-lifecycle.md](lab-6-advanced-lifecycle.md) | Quotes, orders and draft invoices (your own training org) |
| Day 2 planning: set up your pack | [planning-setup.md](planning-setup.md) | No (creates a local folder; needs the repository's files from a clone or a plugin install, which the labs do not) |

Each session file says near its top what it needs.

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
| Lab 3.3 | Original activated order ID → Labs 4 and 5; asset ID and +2 amendment quote ID for Lab 3.3 checks only | Use a facilitator-provided original order for the read-only checks |
| Lab 4.1 | Schedule IDs from the original order → Lab 4.2 | Wait for async creation; if still missing, use a prepared order/schedule/draft set |
| Lab 6.1 (optional) | Activated +1 amendment order ID → Lab 6.4 | Pause; use a facilitator-supplied fixture in your training org |

Core exercises are the numbered lab steps. Stretches are optional. Rows marked as
changing your org above are for your assigned training org only; use reads first.
In the shorter Paris and London Lab 4, skip stretches and use a prepared billing
example if the draft action or schedule creation runs past the timebox.

## Plan and run a harness fixture

Use [txn-data-harness](../../../skills/txn-data-harness/SKILL.md) and its
[command recipes](../../../skills/txn-data-harness/references/command-recipes.md). The harness needs the
Salesforce CLI signed in to your assigned org, Python (with the packages the
[prep page](../partner-workshop-prep.md) lists) and the repository's files
(`workstation`). A clone or a plugin install has those files; a zip or installer install
has only the harness's own folder. The commands below are written to run from the root of a clone, if you have one; from a plugin install, run
them from your own folder as the [discovery guide](../agent-skill-discovery.md) describes
under "Running scripts from a plugin install". Confirm the connected `sf` alias and org ID
match the facilitator's assignment before running any command. The target must be an assigned, disposable workshop org
and the **Infinitech** account in it, which every lab uses. Infinitech is seeded
billing-ready (a default billing account with a Bill To contact); the harness does not
create or set up an account. That matters even though this fixture stops at
`quote_placed`: Lab 3.3 orders and activates the same quote, and Labs 4 and 5 bill and
fulfil that order. Do not use a customer org.

The opt-in workshop setup creates the approver group members, the Lab 5 and 6 fixtures
and the exercise-bank orders for you, and lists what stays manual:
[Workshop lab fixtures](lab-fixtures.md).

For the Lab 3 approval fixture, save this as a temporary local YAML file outside the
repository. The **one** scenario pins the count and stop stage; do not use the packaged
smoke config, which targets a Posted invoice.

```yaml
scenarios:
  - kind: sales_txn_quote
    account: "Infinitech"
    product: QB-GEN-AI-LIC
    selling_model: Term Annual
    currency: USD
    term: {count: 1, unit: Annual}
    quantity: 10
    discount: 20
    count: 1
    with_opportunity: true
    period_boundary: Anniversary
    billing_frequency: Annual
    target_stage: quote_placed
```

Keep `period_boundary` and `billing_frequency` in every variant the labs build from this
recipe. Without them the place call fails on 264 (`INVALID_PERIOD_BOUNDARY`, then a
null `BillingFrequency` on a Term-Defined line); the UI sets both for you.

With the alias and YAML path substituted, plan first:

```bash
python skills/txn-data-harness/scripts/txn_harness.py plan --target-org "<assigned sf alias>" \
  --config "<path to local YAML>" --concurrency 1
```

Ask the agent to stop and show the resolved account, SKU, selling model, currency,
quantity, planned record count and quote-only stage. Compare that with Infinitech
and the shape you intended. After the attendee approves that exact plan, run
the same configuration once:

```bash
python skills/txn-data-harness/scripts/txn_harness.py run --target-org "<assigned sf alias>" \
  --config "<path to local YAML>" --concurrency 1
python skills/txn-data-harness/scripts/txn_harness.py inspect --manifest "<run ID or manifest path>" --json
```

Record the exact manifest from this run, not the most recent run in a shared
workspace. Verify its quote ID and resolved amount in Salesforce. A plan does not
write anything; a failed write may have left records. Inspect its manifest and the
org before switching paths or retrying. Do not use cleanup commands, post invoices,
apply payments or run org-wide usage orchestration in the workshop. The recipe is
bounded to the workshop fixture; a successful plan is not a live run. If it does
not place the expected record, use the manual path after accounting for any records
that were created.

**Facilitator prep:** The CumulusCI flow and tasks named below need a clone with the build
toolchain (`build`); [Workshop lab fixtures](lab-fixtures.md) says which steps run with
less. Training orgs last 14 days, so for London (Day 1 on Jan 19, 2027,
Day 2 on Jan 20) create them no earlier than Jan 7: an org created on Jan 6 can expire on
Jan 20, during Day 2. Confirm each org's expiry date is after the final session.

Smoke the exact one-quote recipe on the assigned release and
persona, in your own org, before relying on it in class, and the later-stage variants
the labs reuse: Lab 4's `QB-API-FLEX` to `order_activated` then
`step --to-stage invoice_draft`, Lab 5's `order_activated` fallback, and Lab 6's
`QB-API-PROD` and `QB-API` cancellation fixtures to `order_activated`.

Before Lab 3.2, the approver groups need members: `Manager`, `Director` and `VP` ship with
none (`force-app/main/default/groups/*.group-meta.xml`), and without one attendees cannot open
**Review** on their approval work items. `prepare_partner_workshop` adds the running user to
all three on the template, and `assign_approver_group_members -o param1 "<logins>"` adds
attendee logins ([Workshop lab fixtures](lab-fixtures.md)); or add each attendee login to
**Manager** by hand (Setup → Public Groups → Manager → Edit). Either way, check that the
attendee login can actually review, as the timing note below says.

Prepare every fallback a lab says the facilitator supplies in each attendee's org, on
Infinitech, so attendees can query and change it. The workshop tasks in
[Workshop lab fixtures](lab-fixtures.md) make the Lab 5 and Lab 6 orders and assets, the
ramp and evergreen fixtures, and the T1 practice item's throwaway price book entry and its stale
state; record the order, order item
and asset IDs the labs ask for from them. The rest is by hand: the Lab 3 approved quote or
activated order; the Lab 4 order/schedule/draft set and an activated amendment order
for the Lab 4.1 stretch; and the Lab 6.4 activated +1
amendment order and its draft (made with **Generate Invoices** when the attendee reaches 6.4,
after 6.2's cancellation; it may draft other ready schedules too, and 6.4 matches by schedule
ID). Two are
shown from your own org instead, because attendees never post invoices or rate usage:
a posted invoice for the Lab 4.2 tax stretch and a rated-usage record for the Lab 4.3
stretch.

**What the org build does not create for Labs 3 to 6.** The training org has the
catalog, pricing, DRO and billing setup and the Infinitech account with its billing
account and Bill To contact. It has no orders, assets or invoices on Infinitech. (With
sample data on, `seed_billing_arrangement_sample` does create three standalone billing
schedules and four sample accounts with billing accounts, none of them Infinitech; see
the [qb-billing README](../../../datasets/sfdmu/qb/en-US/qb-billing/README.md).)
Everything below has to be made per attendee org. Rows marked *harness* have a harness
recipe; rows naming a workshop task are made by the opt-in setup in
[Workshop lab fixtures](lab-fixtures.md).

| Lab | Needed | How to make it |
|---|---|---|
| 3 fallback | Approved training quote or prepared order | UI only: the harness stops at `quote_placed` and cannot approve |
| 4.1–4.2 fallback | Order, billing schedules and a Draft invoice | harness, `step --to-stage invoice_draft` on `QB-GEN-AI-LIC`; recipe not written |
| 4.1 stretch | Activated amendment order | No harness scenario; UI only |
| 4.2 and 4.3 stretches | A posted invoice and a rated-usage example | Facilitator org only (attendees never post or rate); partial routes |
| 5A fallback | Activated license control order (QB-GEN-AI-LIC) | `seed_workshop_lab_fixtures`, fixture `lab5-license` (or harness, `order_activated`) |
| 5A fallback, T2 | Activated QB-COMPLETE order with QB-MSG-STRT ×8 | `seed_workshop_lab_fixtures`, fixture `lab5-bundle` (or the UI) |
| 5A stretch, T2 | Manual DRO steps the attendee can see and complete | The build assigns them to the template's default user, not the attendee login: reassign the step definitions, or give the attendee that user's access |
| 5B T1 | A Stale price book decision table and a throwaway price book entry | The entry from `prepare_partner_workshop` on the template; the stale state from `stale_workshop_practice_entry`, after Lab 4 and shortly before Lab 5 |
| 5 demo | The connected-agent demo | No script yet |
| 6 | `QB-API-PROD` and `QB-API` assets with order and order item IDs | `seed_workshop_lab_fixtures`, fixtures `lab6-renewal` and `lab6-cancel` (or harness, `order_activated`, or the attendee's manual path) |
| 6.4 fallback | Activated +1 amendment order and its draft | UI only, in class |
| 6.3 | A renewal line with an uplift policy | The seed loads *QB Flat Uplift* but attaches it to nothing; 6.3 step 4 sets it on the renewal line with the Salesforce CLI (the UI refuses the save), so attendees without the CLI need you to run or show it |
| 6 stretches | A `TEST-SUB` ramp asset | `seed_workshop_lab_fixtures`, fixture `lab6-ramp` |
| 6 stretches | An Evergreen asset with a draft invoice in its current period | `seed_workshop_lab_fixtures`, fixture `lab6-evergreen` |

Timing: build the Lab 3 and Lab 4 fallbacks before class (Lab 4's account-wide
**Generate Invoices** run may draft them too; the labs match by schedule ID). Build
the Lab 5 and Lab 6 orders after that run, and make the T1 stale state after Lab 4,
shortly before Lab 5: Block 0 refreshes the same price book table. Make the 6.4 draft
fallback in class, only when an attendee reaches 6.4. Before class, also confirm the
attendee login can open **Review** on both Lab 3.2 approval chains (the approver
groups ship with no members), or name the reviewer. If you prepare none of a lab's
fallbacks, tell attendees to skip that step. Show both the proof and any unsupported
step instead of switching to unreviewed API calls.

## Run of show

### Day 1

| Amsterdam | Paris | London (Jan 19, 2027) | Session |
|---|---|---|---|
| 11:00 | 12:00 | 12:00 | Kick-off |
| 11:30 (30 min) | 12:30 (30 min) | 12:30 (30 min) | Environment check |
| 12:00 (60 min) | 13:00 (30 min) | 13:00 (30 min) | Intro: the skills library, and a live demo |
| 13:00 | 13:30 | 13:30 | Lunch |
| 13:30 | 14:00 | 14:00 | Lab 1: Learn the platform |
| 14:30 | 15:00 | 15:00 | Lab 2: Catalog and pricing |
| 15:30 | 16:00 | 16:00 | Break |
| 15:45 | 16:15 | 16:15 | Lab 3: Quote to order |
| 16:45–17:45 | 17:15–18:00 | 17:15–18:00 | Lab 4 and Day 1 wrap (Paris and London: 45 min) |

London uses the Paris timings unless changed.

### Day 2 (all cities)

| Time | Session |
|---|---|
| 08:30 | Recap and Lab 5: Fulfilment and troubleshooting |
| 09:30 onward | Implementation planning ([set up your pack](planning-setup.md) first; workbook shared separately), train-the-trainer and roadmap input, partner feedback |

Lab 6 is optional: a self-paced extension after Lab 5 for attendees who finish early or
already know quote to order. It runs in your own training org, changes it (quotes,
orders, draft invoices) and never posts an invoice.

## Rules for the whole workshop

- Ask for **read-only** answers first. Say explicitly when an assistant may change your
  org.
- Work only in your training org. Never paste customer data, credentials or a
  customer's commercial source into an assistant or into the repository.
- If an answer and the org disagree, the org wins. Note the difference: it is a skill gap
  worth reporting in the roadmap session.

## After the workshop

- Re-run any lab on an org you build yourself: see [org operations](../org-operations.md).
  Building an org needs a clone with the build toolchain (`build`):
  [local installation](../local-installation.md).
- Plan a real project with the [outcome guide](../outcome-guide.md) and the
  [implementation-planning skill](../../../skills/implementation-planning/SKILL.md).
- Contribute a skill or a fix: [CONTRIBUTING.md](../../../CONTRIBUTING.md) and the
  [skill-authoring skill](../../../skills/skill-authoring/SKILL.md).
