# Lab 5: Fulfilment and troubleshooting: predicting the plan, then diagnosing it (60 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** 5A and 5B need only the skill files and your training org in a browser
(`knowledge`). The prompts cite the QuantumBit data plans under `datasets/`: a zip or installer install does not have them, so read or paste them from GitHub, or use a plugin install or a clone. The
harness route to a fallback license order in 5A needs the Salesforce CLI signed in to your training org, Python and the repository's files from a plugin install or a clone (`workstation`). The fixtures a facilitator
prepares for this lab are in [Workshop lab fixtures](lab-fixtures.md), which says what
each of its steps needs.

Fulfilment is where the quote's promises become work: provisioning, activation, the first
invoice. It is also where most day-two problems surface, because a plan that stalls or a
price that drifts is noticed by the customer, not by the person who configured it. This
lab has two halves. In 5A you **predict** the fulfillment plan Dynamic Revenue
Orchestrator (DRO) should create for an order, from the configuration alone, and compare
it with the org. In 5B you **diagnose** a failure with reads only, and decide what you
would change before you change anything.

You may already have built decomposition rules. The aim here is different: to read the
configuration well enough to predict the plan's shape (steps, edges, what completes by
itself and what waits for a person), and to know which evidence separates "waiting" from
"broken".

**By the end you can:**

- predict the steps and dependency edges of a fulfillment plan from decomposition rules,
  scenarios and step definitions, and say which parts are configuration and which DRO
  generates at run time
- tell a plan that is waiting for a person from one that has failed
- diagnose a wrong price, a stuck plan and a product that never reaches fulfilment with reads first, and name
  the smallest safe fix
- say what an amendment does to a plan that is already in flight (the Lab 6 question)

| Min | Block |
|---|---|
| 0–10 | Recap: the lab loop (pick a task, ask with a skill, verify in the org) |
| 10–15 | Facilitator demo (connected agent) |
| 15–37 | 5A Predict, then verify, the fulfillment plan |
| 37–55 | 5B Troubleshooting station (pick one, or two if you are quick) |
| 55–60 | Debrief: where did the prediction differ from the org? |

## Background: how an order becomes a plan

**Configuration, then runtime.** DRO reads three kinds of configuration. A
*decomposition rule* says which technical products a sellable product breaks into. A
*scenario* ties a set of technical products to a step group. A *step definition* (with
*dependency definitions* between steps) says what work happens and in what order. When an
order is activated, DRO combines the rules that match its lines into one *fulfillment
plan*, made of *fulfillment lines*, *steps* and *edges* (dependencies). The plan, the
steps and the edges are runtime records; the rules, scenarios and definitions are the
configuration you can read in advance.

**Scope and merging.** A step can run once per line (line scope) or once per order (order
scope). When two lines decompose to technical products that share a step, the plan can
contain the step twice or merge it, depending on scope. This is the usual reason a
predicted count is off by one. You measure it in 5A rather than assume it.

**Waiting is not failing.** Many steps are manual tasks: they exist so a person (or an
integration) completes them. A plan whose state is InProgress and whose blocking step is
a manual task is working as designed. A message alone is not a failure: on a 264 org a
waiting manual task showed `ExecutionMessage` "Task created successfully", zero retries
and often a `NextEarliestRunTime`. Read what the message says, with `State` and
`RetryAttempts`; an error text and retries are what mark a failed step.
`FulfillmentOrder.Status` does not tell you which: read the plan and its steps.

**Not every product has a plan.** A product with no decomposition rule produces no
technical lines, so the order can activate, bill and have nothing to fulfil. That is a
design decision, not a defect, but it must be a decision someone made.

![DRO app home](img/lab5-dro-app-home.png)
*The Dynamic Revenue Orchestrator app: workspaces, scenarios and rules are configuration.*

![Product fulfillment decomposition rules](img/lab5-decomposition-rules-list.png)
*Decomposition rules: which sellable product maps to which technical products.*

## 5A Predict, then verify, the fulfillment plan (22 min)

**Why:** the customer asks when the purchased service will be usable. Use
[dro-plans](../../../skills/dro-plans/SKILL.md) to trace sales lines to
decomposition, then trace the live plan to its blocking manual work. A prediction
that is wrong gives you a specific rule or source line to inspect.

**Choose a setup path.** On either path, reuse your activated Lab 3 license order for
the warm-up. If it is unavailable, the facilitator can provide its IDs or use the
[one-quote harness recipe](README.md#plan-and-run-a-harness-fixture) on Infinitech
with `discount: 0` and `target_stage: order_activated` to create one license control
order. Use the same SOQL either way. Build the actual QB-COMPLETE bundle in the
configurator: the one-product harness fixture does not test CML or pick its child
lines.

1. **Warm-up (2 min):** ask the skill whether your Lab 3 order (QuantumBit Generative AI
   License) gets a fulfillment plan at all. Check its answer against
   `ProductFulfillmentDecompRule.csv` in `datasets/sfdmu/qb/en-US/qb-dro/`, then against
   the org. (On the reference org the order gets a plan in state Completed with no steps,
   and still a billing schedule: you decide whether that is what a customer expects.)
2. **Place a small order to fulfil:** Infinitech → New Opportunity → New Quote → add
   QB-COMPLETE. In its configurator choose Add-Ons → *Additional Messages - QB Starter*
   (`QB-MSG-STRT`), quantity 8, Term Annual. The seed includes it as a bundle component,
   not a standalone catalog-category entry. Confirm **Bill To Contact** and the billing
   address are set on the quote before Create Order (the order action stops at
   preflight without them). Record all saved order products and selling models after
   Reprice All → Create Order, then activate. If blocked, use a facilitator-provided
   activated order and record its actual composition.

```text
Use the dro-plans skill. My order <order number> contains QuantumBit Complete
(QB-COMPLETE) with Additional Messages - QB Starter (QB-MSG-STRT), quantity 8, and these
order products: <list them>. Predict the fulfillment plan DRO should create: for each
product, which technical products it decomposes to, which step group and steps apply, the step types, and the
dependency edges, with a count of order lines, steps and edges. Say which records are
configuration and which DRO generates at runtime, and which steps you expect to
complete on their own versus wait for a person. Say whether any step could appear twice
and why. Read only: do not change the org or any file. Cite the files you used and mark
anything inferred or measured on one org.
```

- **Chat users paste, in this order:** `skills/dro-plans/SKILL.md`,
  `examples-and-grounding.md`, the "Objects" table and "Key Object Groups" section of
  `datasets/sfdmu/qb/en-US/qb-dro/README.md`, then the small CSVs
  `ProductFulfillmentDecompRule.csv`, `ProductFulfillmentScenario.csv`,
  `FulfillmentStepDefinition.csv` and `FulfillmentStepDependencyDef.csv` from the same
  folder.
- **Agent users:** the agent finds these itself from a plugin install or a clone; with a
  zip or installer install, have it read the `datasets/` files on GitHub.
- **Write your counts down first** (order lines, steps, edges), then verify.
- **Verify in the org:** Order → **Fulfillment** (some layouts label it
  **Fulfillment Lines**) → **View Orchestration Plan**. Record the order products,
  plan ID, step states and dependency count. In the [query pack](query-pack.md#fulfilment),
  use the order ID for the product, plan and step statements and the plan ID for edges.
  Do not use `FulfillmentOrder.Status` as the signal.
- **Success:** your predicted counts match the org, or you can explain every difference
  with evidence (a missing credential, scope merging, a step that completed itself).
- **What to notice:** the seed maps QB-MSG-STRT to two technical products; a narrower
  reference example had five steps and four edges. The **Amsterdam full-bundle run**
  had six order lines (root, messages ×8, services, AEH, API management, and database),
  **11 steps and 11 edges**. Three *Provision Licensing/Features* tasks and
  *Assign Resources* were In Progress with a task-created message and zero retries.
  Ask the skill to attribute each step to its source and explain what the extra
  bundle lines changed; neither count is a requirement for a different composition.
  **Earlier bundle orders on the same account add to the plan.** Three QB-COMPLETE orders
  of about the same size, activated on Infinitech one after another, gave 7, 12 and 17 fulfillment lines, 11, 15 and 19
  steps, and 11, 23 and 41 edges: each later plan also held *Cancel* lines for the earlier
  orders of the same products [Measured: 2026-12-27, 264, Enterprise scratch].
  If your count is above 11, look at which orders came first (the prepared
  `lab5-bundle` and `bank-mixed` fixtures count too).
- **Stretch (throwaway order only, not reversible):** in the plan UI, complete a manual
  step on a separate throwaway order and watch which step starts next. Do not advance
  steps on the order you will diagnose in T2.
- **Stretch for experienced attendees (count-the-steps race):** before you look, predict
  which of QB-GEN-AI-LIC and QB-MSG-STRT gives the longer plan, and by how many steps.
  Then decide, for a customer who sells both, whether "no plan" for the first is a gap or a
  design.

## 5B Troubleshooting stations (18 min)

Pick one. Diagnose with reads first; change nothing until your assistant has told you
what it expects the fix to do. The point is the order of work: symptom, hypothesis, the
smallest read that would confirm or kill it, and only then the change.

### T1. "The price doesn't match the price book"

**Why:** the most common ticket on a working build, and the one where pressing refresh
destroys the evidence.

Start with a facilitator-prepared stale fixture. For the optional write path, use
only a facilitator-designated throwaway price book entry, never a shared lab entry.
On the optional write path only: record the entry ID, base price and initial quote
price, change the entry by +1, then price a quote line. **If your facilitator prepared the
stale fixture, skip the +1:** the entry already reads 101 while the table still holds 100,
so a new line prices at 100. The prepared entry belongs to *Workshop Practice Item*, which is only in the **QuantumBit Services** catalog; Browse
Catalogs opens on *QuantumBit Software*, so switch catalogs first.

```text
Use the decision-tables and troubleshooting skills. Quote line <SKU> shows a price that
does not match a price book entry that was edited recently. Diagnose read-only first: tell me
which table is likely stale, how to confirm it in the UI and with a query, and what
refresh you would run. Do not change anything until I say go. Cite the sections you
used.
```

- **Paste:** `skills/troubleshooting/SKILL.md`, `pricing-and-rating-errors.md`,
  `skills/decision-tables/SKILL.md`.
- **Verify:** Home → Decision Tables shows the table Stale, naming the object. The
  `DecisionTable.Status` field reads Active for every table, fresh or stale, so it cannot
  show this: use the page for freshness and the query for the sync dates and `RefreshStatus`.
  Query: `SELECT DeveloperName, Status, RefreshStatus, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable WHERE DeveloperName = 'Price_Book_Entry_Decision_Table_v2'`

  ![Decision tables in Setup](img/lab2-decision-tables-setup.png)
  *Setup → Decision Tables lists each table and its status.*
- **Optional write path: fix, then restore.** Once your assistant has said what the refresh should change,
  refresh only that table: Home → **Decision Tables** → select it → **Refresh 1 selected**.
  Wait until the query above shows the later sync date after your refresh and `RefreshStatus` `Completed`
  (Fresh alone doesn't show that). [The wait rule](../../../skills/decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing)
  says when to stop instead: `Failed`, `CompletedWithWarnings`, or no result after about 10 minutes. Then price
  the item again and confirm the new price: add it on a new line, or clear the saved line's **Sales Price** and
  save. **Reprice All alone does not move a saved line**: the procedure copies the list price to the sales price only
  when the sales price is empty, so the line reads List Price 101 and Sales Price 100
  [Measured: 2026-12-27, 264, Enterprise scratch]. Restore the original entry price (100 for the prepared entry), refresh the same
  table once, wait the same way, then price a new line and confirm the baseline again.
- **What to notice:** only the one table the edit affects goes Stale. A refresh of
  everything would have fixed the price and taught you nothing about which table it was.

### T2. "My fulfillment plan is stuck"

**Why:** support calls say "stuck" for both a plan waiting on a person and a plan that has
failed. They need different responses.

```text
Use the dro-plans and troubleshooting skills. The fulfillment plan for order <id> stays
InProgress. Tell me which step blocks it and why, using only reads. Do not complete,
retry or edit any step. Mark which conclusions come from a measurement on one org.
```

- **Verify:** use [troubleshooting](../../../skills/troubleshooting/SKILL.md)
  to rank explanations, then run the step query in the
  [query pack](query-pack.md#fulfilment). Compare `State`, `ExecutionMessage` and
  `RetryAttempts` on every candidate blocker. Do not retry
  a step when the evidence says a manual task is waiting.
- **Success:** you can name the blocking step and say whether it is waiting for a person
  or has failed. In the reference run the plan waited at *Provision Licensing/Features*, a manual
  task. Report what the step records say on your actual order.
- **What to notice:** which values would tell you it had failed (an error in the
  execution message rather than "Task created successfully", retry attempts above zero,
  a failed state), and which person or system the customer would need to
  assign to the manual task for the plan to move.

### T3. "The add-on was sold but nothing was provisioned"

**Why:** a product that bills but never reaches a fulfilment step is a gap nobody notices
until the customer asks where their service is. The cause is in the decomposition setup,
not in the plan, so the plan's own records cannot tell you.

```text
Use the dro-plans and troubleshooting skills. A customer bought Additional API Prod
(QB-API-PROD) and Additional API (QB-API) on the same order. Additional API reaches a
provisioning step; Additional API Prod does not. Tell me which configuration decides
whether a product is decomposed, why the two differ, and the smallest change that would
give QB-API-PROD the same steps. Read only: do not change the org or any file. Cite the
files you used and mark anything inferred.
```

- **Paste (chat users):** `skills/dro-plans/SKILL.md`, then
  `ProductFulfillmentDecompRule.csv` from `datasets/sfdmu/qb/en-US/qb-dro/` and the
  `QB-API` and `QB-API-PROD` rows of `datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv`.
- **Verify in the org:** run the decomposition-rule query in the
  [query pack](query-pack.md#fulfilment) for both SKUs. If you have an activated order
  that holds either product (your Lab 6 source order, or one the facilitator prepared),
  run the plan and step queries on it as well. **Do not create a rule.**
- **Success:** you can say which rule matches QB-API, why none matches QB-API-PROD, and
  whether the fix is a product rule or a classification on the product.
- **What to notice:** rules match a source product *or* a source classification. In the
  seed, QB-API has two product rules and QB-API-PROD has none, and QB-API-PROD has no
  classification either. Ask the skill which of the two fixes would also cover the next
  add-on the customer launches.

## Going further: fulfilment through the lifecycle

These are the questions that matter once the first order works. Ask with the named
skills, read only, and predict before you look. [Lab 6](lab-6-advanced-lifecycle.md) (if
your facilitator runs it) tests several of them in your own training org.

1. **Amendment of an order that is still in flight.** A customer adds units while the
   plan waits at Provision. Does the amendment create a second plan, change the first or
   queue behind it? What does the skill say, and where does it say "measured"?
   (dro-plans, asset-lifecycle-changes)
2. **Cancellation and credits.** Cancel a line whose plan has completed. Which part of
   the work is undone by the platform, and which is the customer's team's job?
3. **A manual step nobody owns.** Who is assigned to *Provision Licensing/Features* in
   your design? What does the customer see while it waits, and what reminds anyone?
4. **Billing without fulfilment.** QB-GEN-AI-LIC bills with an empty plan. Which
   checks would catch a product that should have had a rule and does not?

## Debrief

- Which evidence did you collect before you proposed a fix?
- Which conclusion did the skill label as measured on one org, and why does that matter?
- Where did your plan counts differ from the org, and which part of the configuration did
  you misread?

**Take away:** predict the plan from configuration, count it, then measure; a plan that
waits on a manual task is not a failed plan; read the step before you retry anything; and
refresh only the table the evidence points at.
