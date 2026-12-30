# Lab 4: Usage, rating and billing: from the activated order to the invoice (60 min; Paris 45 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** 4.1 to 4.3 need only the skill files and your training org in a browser
(`knowledge`). The optional connected-agent demo after 4.2 runs the transaction data
harness, which needs the Salesforce CLI signed in to your training org, Python and the repository's files from a plugin install or a clone (`workstation`).

Everything you configured in Labs 2 and 3 is judged at the invoice. A price that was right
on the quote, an amendment that co-termed correctly and a ramp with the right uplift all
still have to produce the right billing schedule, the right invoice line and the right
tax, and usage has to be recorded and rated in the right order to reach the invoice at
all. This lab follows your activated Lab 3 order into billing, reads a draft invoice, and
reads the design behind usage and rating.

If you have set up billing before, spend the time on what changes at the edges: which
fields a billing schedule takes from the order line, what an amendment or a cancellation
does to schedules already created, and why usage fails silently. The stretches and the
"Going further" list are written for that.

**By the end you can:**

- trace an order line to its billing schedule and say which setup records and defaults
  shaped it (and which ones are empty on this build)
- generate an on-demand invoice and read draft versus posted tax
- describe the usage pipeline (resources, policies, grants, rate cards) and the order in
  which usage must be recorded and orchestrated so it rates
- name two lifecycle events (amend, cancel) and say what each does to billing

| Min (60) | Min (Paris 45) | Block |
|---|---|---|
| 0–6 | 0–5 | Facilitator demo: the usage pipeline |
| 6–20 | 5–15 | 4.1 Billing setup behind your order |
| 20–35 | 15–28 | 4.2 Generate and read an invoice |
| 35–50 | 28–35 | 4.3 Usage and rating design (read only) |
| 50–60 | 35–45 | Day 1 wrap |

## Background: what turns an order into an invoice

**Billing schedules.** When an order is activated, a flow
(`RLM_Order_to_Billing_Schedule_Flow` in this build) creates *billing schedules*
asynchronously: expect them within a minute or three. A billable line can have multiple
schedules; the Amsterdam workshop org returned four for one item on an existing order.
A schedule carries an amount, billing type (advance or arrears), term and start.
`BillingSchedule.ReferenceEntityId` points at the order, on every schedule.
`BillingSchedule.ReferenceEntityItemId` points at the order item for a sale or an added
quantity, and at the item's `OrderItemDetail` for a reduction or a cancellation (Lab 6.2)
[Measured: 2026-12-27, 264, Enterprise scratch].

**Setup records and defaults.** Billing policy, treatment, legal entity, tax policy and
payment term shape how a schedule invoices. A build picks defaults so every line has
something. On a default build the Lab 3 order's schedule is Advance, one year, ready for
invoicing, with the legal entity, tax policy and payment term defaults. The order line
carries *Billing Treatment - USA - Advance* (from *Billing Policy - Advance*). The schedule
points at that treatment's **item**, and its own `BillingTreatmentId` stays empty
[Measured: 2026-12-27, 264, Enterprise scratch]. That empty
field is not a missing setup record.

**Invoices.** An invoice run takes the schedules that are ready on a target date and
creates one invoice per billing account and date. A *Draft* invoice shows estimated tax and
can be regenerated; a *Posted* invoice carries actual tax and cannot be deleted. A
scheduled bill run is a batch scheduler record; this build ships them **Inactive**, so
nothing bills on its own.

**Usage and rating.** Usage is metered consumption. A *usage resource* defines what is
measured; a product's *usage resource policy* ties a product to a resource, with a grant
and an overage policy; a *rate card* with entries prices what is consumed. The pipeline
has an order: record usage into a period, orchestrate (summarise and rate) the period,
then read the result. Orchestrate first and a period that ended more than about three days
ago closes empty, with no error
[Measured: 2026-12-25 to 2026-12-28, 264, one Developer shape scratch org, one resource rated daily].
One monthly period closed the same way: it ended on 26 December, took usage recorded after a
run, and closed with the daily run of 30 December [Measured: 2026-12-28 to 2026-12-30, 264, one
Developer shape scratch org, one asset, the default period boundary].
This is why the lab reads the design and does not record usage.

**Payment terms live in two places.** The quote's Net 60 from Lab 3 is a custom field the
approval reads. The `PaymentTerm` records billing uses are separate. Which one does a
customer mean by "Net 60"? Keep the question for 4.1.

![Rate cards](img/lab4-rate-cards-list.png)
*Rate cards in the org: the price side of usage.*

## 4.1 Billing setup behind your order (14 min)

**Why:** a wrong invoice almost always starts as a wrong or missing setup record. You
need to find which one without clicking through every billing page.

```text
Outcome: For the order I activated in Lab 3, explain which billing policy, treatment,
frequency and payment term apply to each line and what creates its billing schedule.
Skill: use the billing-setup skill (shipped-billing.md) and the billing-operations skill.
Scope: read only.
Proof: cite files, tag claims, mark inferred.
```

- **Paste:** `skills/billing-setup/SKILL.md`, `shipped-billing.md` and
  `skills/billing-operations/SKILL.md`.
- **Verify in the org:** open the order → Order Products and read Billing Frequency and
  Billing Treatment (expect *Billing Treatment - USA - Advance*). Then:

  ```sql
  SELECT Id, ReferenceEntityItemId, TotalAmount, BilledAmount, Status FROM BillingSchedule
    WHERE ReferenceEntityId = '<order>'
  SELECT Name, IsDefault FROM PaymentTerm
  ```

- **Success:** you can trace the schedules to their billable order items and say
  where the quote's payment terms (Lab 3, Net 60) do and do not connect to billing.
  If schedules have not appeared yet, wait a few minutes and query again; if they
  still do not appear, use the facilitator's prepared set (README, "What the org build
  does not create", Lab 4.1–4.2 fallback row). Record all matching schedule IDs for 4.2.
- **What to notice:** group rows by `ReferenceEntityItemId`. Bundle components can
  be separate order items, and the same item can appear more than once. Compare
  schedule amounts with the billable lines; `BilledAmount` is what has already
  been billed, not the scheduled total. It stays empty while the invoice is a draft.
- **Stretch:** run the "Decide how lines are billed" prompt in
  [Example prompts](../example-prompts.md) for a 12-month term invoiced monthly.
- **Stretch for experienced attendees:** ask billing-setup and asset-lifecycle-changes
  what happens to these schedules once a +2 amendment like the Lab 3.3 quote is ordered
  and activated: a new schedule for the delta, a change to the first, or both? Predict, then query the
  schedules if the facilitator prepared an activated amendment order in your org
  (README, "What the org build does not create", Lab 4.1 stretch row).
  Otherwise defer the measurement to Lab 6.4.

## 4.2 Generate and read an invoice (15 min)

**Why:** the invoice is the first place a customer sees your configuration. Reading
draft against posted tax shows what is final and what is still an estimate.

```text
Outcome: Tell me how to generate an on-demand invoice for my Lab 3 order on Infinitech,
what Draft versus Posted means for tax, and what to query afterwards.
Skill: use the billing-operations skill (invoicing.md).
Scope: read only; I will click.
Proof: cite files, tag claims, mark inferred.
```

- **Paste:** `skills/billing-operations/SKILL.md` and `invoicing.md`.
- **Do it:** on the Infinitech account, open **Generate Invoices**
  (under **Show more actions** if hidden). Set the target date and invoice date to
  today (the dialog starts from the UTC date, which can be tomorrow for you), and confirm **Status = Draft** before choosing **Generate**. Wait for the
  asynchronous run, then open its draft from the account's Invoices related list or from Billing → Invoices. If the action
  is unavailable, ask the facilitator for a prepared order/schedule/draft set (README,
  "What the org build does not create", Lab 4.1–4.2 fallback row). Do not
  choose a draft just because it is the latest one on the account. **Never post.**
- **Verify:**

  ```sql
  SELECT Id, InvoiceId, BillingScheduleId
  FROM InvoiceLine WHERE BillingScheduleId IN ('<scheduleId>')
  SELECT Id, Status, Balance, TotalAmount, InvoiceBatchRunId FROM Invoice WHERE Id = '<invoiceId>'
  SELECT InvoiceLineId, TaxAmount, TaxCode FROM InvoiceLineTax WHERE InvoiceLine.InvoiceId = '<invoiceId>'
  SELECT BillingSchedulerName, Status, JobType FROM BillingBatchScheduler
  ```

- **Match the records:** replace `<scheduleId>` with a schedule ID from 4.1 (add more
  quoted IDs to the list if needed). Use the matching line’s `InvoiceId` for
  `<invoiceId>` and confirm it is the draft from this run. Other lines on the same
  invoice may be for other orders. If there is no match, do not claim a pass.
- **Success:** a Draft invoice with line evidence tied to your order. The Amsterdam
  check matched a newly generated draft line to the exact schedule of an isolated
  license order. The batch schedulers read
  Inactive (no bill run starts in a build).
- **What to notice:** one invoice per billing account and target date, so lines from
  the original order and from an activated amendment can land on the same invoice.
  Where an amendment's delta is billed is measured in Lab 6.4.
- **Stretch (read only):** compare draft tax with the posted example the facilitator
  shows. Use the "Choose billing operations" prompt in
  [Example prompts](../example-prompts.md) and say which of its answers differ between
  a draft and a posted invoice.

### Optional connected-agent demo: what a manifest lets you prove

Verify the earlier approved order first, using 4.1 and 4.2. The harness is also a
way to demonstrate the same evidence chain on a *separate* fixture, not a way to
invoice the UI-created Lab 3 order from its quote-only manifest.

On Infinitech, copy the [one-quote recipe](README.md#plan-and-run-a-harness-fixture)
to a **new** temporary file. Pin `product: QB-API-FLEX`, `quantity: 1`, `discount: 0`,
`count: 1` and `target_stage: order_activated`; remove the license-specific
`selling_model` and `term` pins (keep `period_boundary` and `billing_frequency`) and
have the plan resolve the correct price book entry. If the plan is ambiguous or caps
before activation, stop and use an approved fixture from the facilitator. Do not
switch accounts or stages silently.

After a successful plan and explicit approval, run once, inspect the exact
manifest, then confirm its activated order and schedule IDs in Salesforce.
Ask the agent to show the continuation scope and obtain approval before running
only the Draft stage on that same manifest:

```bash
python skills/txn-data-harness/scripts/txn_harness.py step --target-org "<assigned sf alias>" \
  --manifest "<exact manifest file from this run>" \
  --account "Infinitech" \
  --to-stage invoice_draft
```

Do not add a `usage:` block or run the harness's `rate`. The stage runner passes the
usage-upload checkpoint on its way to Draft; without a usage block it writes
no usage. Inspect the manifest again and verify the invoice ID, Draft status,
exact schedule-to-line match and tax using the checks above. If the draft step fails,
inspect for a partial result before doing anything else. Never continue to posting.
Browser/UI attendees can use their own 4.2 result or the facilitator's prepared
Draft and compare the IDs and evidence, without needing a CLI.

## 4.3 Usage and rating design, read only (15 min)

**Why:** usage is the part of billing that fails without telling you. If you can read the
design (resources, policies, rates, order of operations) you can say in advance whether a
customer's metered product will rate.

```text
Outcome: For QB-DB-TOKEN on this org, list its usage resources, grant, overage policy
and rate card entries, and the order in which usage must be recorded and orchestrated
so it rates.
Skill: use the usage-consumption skill (usage-setup.md) and the rate-management skill.
Scope: read only.
Proof: cite files, tag claims, mark inferred.
```

- **Paste:** `skills/usage-consumption/SKILL.md`,
  `skills/rate-management/SKILL.md`, and only the "The one thing to know
  first" section of [the usage runbook](../usage-consumption-runbook.md). Do not paste
  or follow its steps 1–4: they record usage and run org-wide orchestration, which this
  lab and the workshop rules forbid.
- **Verify:**

  ```sql
  SELECT ProductUsageResource.Product.StockKeepingUnit, ProductUsageResource.UsageResource.Name,
         UsageOveragePolicy.OverageChargeable
    FROM ProductUsageResourcePolicy WHERE UsageOveragePolicyId != null
  SELECT Name, Type, EffectiveFrom, EffectiveTo FROM RateCard
  ```

  (Field names for rate card entries: check `references/domains/usage.md` in the data-model skill
  or ask your assistant to describe `RateCardEntry`.)

  ![Usage resources](img/lab4-usage-resources-list.png)
  *Usage resources in the org.*

  ![QB-DB-TOKEN usage](img/lab4-qb-db-token-usage.png)
  *QuantumBit Database (Token Based): the Usage tab on the product.*
- **Success:** you can state the rule "record usage before you orchestrate" and why
  breaking it leaves a period empty. Read the usage and rate design only: **do not
  record usage** in your org. (On the reference org there are three rate cards, six of
  the 23 policy rows carry an overage policy, all on the two anchor products QB-DB and
  QB-DB-TOKEN.)
- **What to notice:** a product with a resource but no overage policy has nothing to
  charge when usage exceeds the grant. Which product in a customer's catalog would that
  silently affect?
- **Stretch (read only):** look at the rated-usage record the facilitator shows.
  Trace it back to the usage resource and rate card without recording or rating usage.

## Going further: billing across the lifecycle

Ask with the named skills, read only, and predict before you look. None of these needs
new data; use the Lab 3 amendment quote to reason about the first two, not as evidence
of an activated amendment.

1. **Amend down versus cancel.** Quick Rule 6 of asset-lifecycle-changes says credits
   depend on the selling model. For a Term Defined line and an Evergreen line, what does
   the credit look like on the quote, and what on the invoice? (asset-lifecycle-changes,
   billing-operations)
2. **Backdated changes.** What happens to invoices already generated when an amendment
   starts in the past? (rlm-business-apis → `backdated-asset-lifecycle.md`)
3. **A ramped contract.** Each ramp segment is its own line. Predict the number of
   schedules for the Lab 3.1 ramp if it were ordered and activated, and which amount each
   carries. (ramped-quotes, billing-setup)
4. **Milestone billing.** A service line bills on completion, not on a date. What
   decides when its schedule becomes ready? (billing-setup → `milestone-billing.md`;
   it is the same *Initiate Billing* milestone you will see in the Lab 5 plan.) The
   seed loads *Milestone Billing Policy - Software* but attaches it to no product, so
   this one is prediction-only.

## Day 1 wrap

1. **What we did:** catalog and pricing this morning; quote to cash this afternoon: a
   ramp prediction, an approval, an amendment quote and a draft invoice.
2. **The pattern:** pick the task, ask with a skill, verify in the org. Who caught the
   assistant making an `[inferred]` claim that the org contradicted?
3. **Three traps to remember:** finish ramps with Reprice All. Never reprice a lifecycle
   quote after activation. Never orchestrate usage before recording it.
4. **Where the skills are thin:** write one gap on a sticky note or in the form. We read
   them tomorrow.
5. **Tomorrow:** fulfilment and troubleshooting, then implementation planning. Keep your
   org; the Lab 3 order is reused.
6. **Keep going:** [keep-learning.md](keep-learning.md) follows a deal through the whole
   lifecycle with the skills that cover each stage.
