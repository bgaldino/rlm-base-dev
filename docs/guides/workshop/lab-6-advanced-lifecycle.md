# Lab 6: Advanced lifecycle (60 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

In this lab you reason about what happens to a sold asset after day one. You start with
an active subscription asset in the Lab 6 training org and change it: add quantity,
remove quantity, cancel and renew it. For each change, predict the result with a skill,
make the change in the org, compare the quote, order, asset and billing records with
your prediction, and explain any gap.
This lab changes your org: it creates quotes, orders and draft invoices. It never posts
an invoice.

**If you already work with Revenue Cloud,** go straight to the stretches. They cover swap,
a change made in the middle of a ramp, and what a backdated change does to an invoice
you already raised.

Why this lab? Day-one quoting is the easy half of a subscription business. Customers
change what they bought, and every change must price against a term that is already
running, land on the asset in a form you can report, and reach billing and fulfilment
without double counting. Partners get asked "what will this customer be charged?" the
moment a change happens. If you can predict the answer from a skill, and then show
where the org differs, you can answer with confidence rather than hope.

**By the end you can:**

- predict the price of an amendment, a reduction and a cancellation from the change date
  and the term
- read an asset's state periods and actions and say what each change did to quantity,
  recurring revenue and amount
- say what happens to billing schedules, a draft invoice and fulfilment when an asset
  changes
- explain why renewal uplift does or does not appear on a renewal quote
- name two things the org does that the skills do not say, with the record that shows them

| Min | Block |
|---|---|
| 0–5 | Facilitator brief and demo of 6.1 |
| 5–20 | 6.1 Add quantity in mid-term |
| 20–35 | 6.2 Remove quantity and cancel |
| 35–45 | 6.3 Renew, and where uplift comes from |
| 45–55 | 6.4 How billing and fulfilment react |
| 55–60 | Debrief |

## Before you start

- **Start with the one-year `QB-API-PROD` asset.** Confirm with the facilitator that it
  is available in the Lab 6 training org. If it is missing, ask for an active subscription
  asset and its source order in that org before continuing. The facilitator can prepare
  the one-year asset with the repository's quote-to-asset script (see the facilitator guide).
- Write down the asset ID and its original activated order ID. Lab 3.1 is a ramp
  prediction, and [Lab 3.3](lab-3-quote-to-order.md#33-order-activate-amend-19-min) ends
  with an amendment quote. You do not need an amendment order from Lab 3. Create and
  activate the +1 amendment order in [section 6.1](#61-add-quantity-in-mid-term-15-min)
  and save its ID for [section 6.4](#64-how-billing-and-fulfilment-react-10-min).
- For the ramp-specific stretches only, ask the facilitator for a seeded `TEST-SUB`
  ramp asset. Skip those stretches if one is not available.
- **Chat assistant users:** paste the `SKILL.md` each exercise names, then paste any
  sub-file the assistant asks for. If the answer cites a file you did not paste, treat
  that part as `[inferred]` and paste the file.
- **Coding-agent users:** keep the full repository open. If your agent is connected to the
  org, add "on my org `<alias>`, read-only SOQL only" to the Ask, and make the changes
  yourself in the UI.
- Name every quote, opportunity or note you create with the prefix `WS-LC`. Do not delete
  anything and do not post an invoice.
- Write your prediction down **before** you look at the org. Keep a note of each gap
  between the two. You use the notes in the debrief.

## Background: the ideas this lab uses

**Asset, state periods and actions.** An asset is what the customer owns. Each time its
quantity or price changes, the asset records a *state period* (a date range with a
quantity, a recurring amount and an amount) and an *asset action* (what changed, by how
much, and which category of change it was: upsell, downsell, cancellation, renewal, swap).
The state periods answer "what did the customer have on date X?"; the actions answer
"why did it change?".

**Amendment and co-terming.** An amendment adds or removes quantity on an existing asset
in the middle of its term. Co-terming means the change ends when the asset's term ends,
so the added quantity is charged only for the days that are left. You do not start a
new term.

**Proration and delta lines.** A change line is not the whole asset again. It is a
*delta*: only the added or removed quantity, priced for the days from the change date to
the end of the term. A removal is a negative line, and its amount is a credit.

**Credits.** A credit is the negative amount a reduction or cancellation brings. How the
amount is worked out depends on the selling model: a term subscription credits the unused
part of the term; an evergreen subscription credits by billing period; a one-time sale
credits the whole price. The skills say what to expect for each.

**Renewal and uplift.** A renewal starts a new term for the asset. A *price revision
policy* can raise the price at renewal by a percentage or a fixed amount. Check the
source order line and renewal quote line for the policy, then compare the priced renewal
with your prediction.

**Billing and fulfilment.** Order activation creates billing schedules (when to bill, how
much) and a fulfilment plan (the steps to deliver). An amendment gets its own schedule
and plan, and links back to the original. A draft invoice is billed from a schedule
without being posted, so it can be inspected safely.

<!-- shot: lab6 asset record with the Asset State Period related list -->
*An asset's state periods: a date range, a quantity and a recurring amount each.*
<!-- shot: lab6 asset record with the Asset State Period related list -->

## 6.1 Add quantity in mid-term (15 min)

**Why:** this is the most common change a customer makes, and the one where partners
quote the wrong number, usually by pricing the added quantity for the whole term rather
than the days left.

**Ask:**

```text
Outcome: predict the amendment line for adding 1 unit to my asset, and the asset's
state periods after activation.
Skill: asset-lifecycle-changes, then rlm-business-apis (backdated-asset-lifecycle.md).
Scope: read only; do not change an org or a file. My asset is <product, quantity, unit
price per year, term start and end, selling model>, and I amend on <date>.
Proof: show the formula and the quote line fields (quantity, start, end, unit price,
total), the state periods I should see, the asset action, and the billing schedule that
should appear. Cite the files you used and mark anything you inferred.
```

**Paste (chat users):** `.cursor/skills/asset-lifecycle-changes/SKILL.md` and
`amendments-and-attributes.md`.

**A good answer** prices the added unit for the days from your amendment date to the end
of the term, as a fraction of the year; says the line carries the added quantity only;
says the asset gets a new state period starting on the amendment date with the higher
quantity; says an upsell action is recorded; and says billing creates a separate schedule
for the amendment linked to the original.

**Verify in the org:**

1. Open the asset (App Launcher → **Assets**, or Account → **Assets**). Note quantity,
   term end and unit price.
2. Start the amendment: on the asset use the **Amend** action. If you do not have it,
   open the account's **Managed Assets** view (see [Lab 3.3](lab-3-quote-to-order.md#33-order-activate-amend-19-min)).
   Set the predicted change date and a quantity change of +1, and output a **Quote**.
   `[inferred]` The exact action labels vary by release; ask the facilitator if you cannot
   find them.
3. Wait for the quote to price, then record the line's quantity, start, end and total.
4. Create the order from the quote, wait for it to price, and set it to **Activated**.
   Save this amendment order ID for section 6.4. Activation needs a bill-to contact and a
   billing address on the order. If the order is refused, add them.
5. Back on the asset, open **Asset State Periods** and **Asset Actions**. Run:

   ```sql
   SELECT StartDate, EndDate, Quantity, Mrr, Amount
   FROM AssetStatePeriod WHERE AssetId = '<asset id>' ORDER BY StartDate
   ```

   ```sql
   SELECT Type, CategoryEnum, ActionDate, QuantityChange, MrrChange, ProductAmountChange
   FROM AssetAction WHERE AssetId = '<asset id>' ORDER BY ActionDate
   ```

<!-- shot: lab6 quote line of the amendment with quantity, dates and total -->

**Success:** you predicted the line total within a rounding cent, and you can say which
state period holds the higher quantity.

**What to notice:** compare your predicted *recurring amount* on the new state period with
what the org shows. Say which one, if any, differs and what the skill says about it.

**Stretch:** if your asset is a ramp, amend in year 1 and then look at the year 2 and year
3 state periods. Predict first whether the extra quantity carries into them.

## 6.2 Remove quantity and cancel (15 min)

**Why:** a reduction and a cancellation produce credits, and credits are where finance
teams challenge numbers. You need to know the formula and when it takes effect.

**Ask:**

```text
Outcome: predict the quote line and credit for (a) removing 1 unit and (b) cancelling the
whole asset on <date>, for my selling model, and say what the asset shows before and
after the effective date.
Skill: asset-lifecycle-changes (prices-renewals-credits.md, cancel-swap-and-linking.md).
Scope: read only; do not change an org or a file. Asset: <product, quantity, unit price,
term, selling model>.
Proof: the formula with my numbers, the sign and size of the quote line, the asset
quantity and end date after activation, and what happens to the billing schedule. Cite
the files you used and mark anything you inferred.
```

**Paste (chat users):** `.cursor/skills/asset-lifecycle-changes/SKILL.md`,
`prices-renewals-credits.md` and `cancel-swap-and-linking.md`.

**A good answer** gives a negative line for the removed quantity, shows how the credit
follows from the unused part of the term for a term subscription (and from the billing
period for an evergreen one, and the whole price for a one-time sale), and separates the
*quote* amount from what the *invoice* later does.

**Verify in the org:**

1. On your amended asset, choose **Amend** again with a quantity change of -1 and a
   future date (for example a month ahead). Output a quote. Record the line.
2. Create and activate the order, as in 6.1. Check the state periods and the asset action.
3. On a separate cancellation fixture supplied by the facilitator (keep the amended
   asset for 6.3), choose
   **Cancel** with the effective date you predicted. Output a quote. Let it price and save the quote
   total and line quantity **before activation**.
4. Create and activate the cancellation order. Record its ID. Compare the asset’s
   **Lifecycle End Date** and the quantities in **Asset State Periods** before and after
   the effective date. Do not rely on the Asset Quantity field.
5. Open **Billing Schedules** for the order's item and read any cancellation date:

   ```sql
   SELECT Id, Category, Status, TotalAmount, CancellationDate, OriginalBillingScheduleId
   FROM BillingSchedule
   WHERE ReferenceEntityItemId IN
     (SELECT Id FROM OrderItem WHERE OrderId = '<cancellationOrderId>')
   ```

6. **Do not reprice or place the cancellation quote again after activation.** Use the
   captured quote total, state periods and billing records to reconcile the credit.

<!-- shot: lab6 cancellation quote with negative line -->

**Success:** you predicted the sign and size of both credits and can say which date the
asset's end date takes.

**What to notice:** what happens on the asset when the effective date is in the future,
and whether any negative billing schedule exists. Compare with what the skill says.

**Stretch:** cancel an evergreen asset with a date in a period that already has a draft
invoice. Predict what the invoice does, then check (6.4 shows how).

## 6.3 Renew, and where uplift comes from (10 min)

**Why:** partners promise customers a renewal price. Whether it goes up depends on setup,
not on the renew button.

**Ask:**

```text
Outcome: predict the renewal quote for my asset starting the day after the term ends:
quantity, unit price, total, and whether a price uplift applies.
Skill: asset-lifecycle-changes (prices-renewals-credits.md), pricing-setup (price revision
policies).
Scope: read only; do not change an org or a file.
Proof: which source order and renewal quote line fields show the policy, the quantity the renewal
takes (original or latest), the formula, and how to see it on the quote line. Cite the files
you used and mark anything you inferred.
```

**Paste (chat users):** `prices-renewals-credits.md`, then the price revision section of
`.cursor/skills/pricing-setup/SKILL.md`.

**A good answer** says the renewal takes the asset's current quantity, prices at the
asset's last price unless a price revision policy is attached, and names where the policy
sits so you can look for it.

**Verify in the org:**

1. Open the asset’s source order line and record its ID. Check its price revision policy
   on the record or with this query:

   ```sql
   SELECT Id, PriceRevisionPolicyId FROM OrderItem WHERE Id = '<sourceOrderItemId>'
   ```

2. Choose **Renew** on the asset, with a start the day after the lifecycle end. A start
   before the term ends is refused or priced oddly for a ramp (see the stretch).
3. When the quote has priced, open the line and record quantity, unit price, total, and
   the price revision policy and the uplift in pricing details, if shown. A populated
   policy alone does not prove that uplift was applied.
4. Optional: activate the renewal and check the asset's lifecycle end date and the last
   state period.

<!-- shot: lab6 renewal quote line with uplift fields -->

**Success:** you can say, from a record, why uplift is or is not on your renewal.

**What to notice:** which quantity the renewal used if you reduced the asset earlier.

**Stretch:** renew a ramp asset with a ramp option **before** its term ends, and look at
the price of the first segment. Ask the `ramped-quotes` skill what it expects.

## 6.4 How billing and fulfilment react (10 min)

**Why:** a change that is right on the quote can still bill wrongly. This is the cheapest
place to catch it, because a draft invoice can be inspected without posting.

**Ask:**

```text
Outcome: predict, for the amendment I made in 6.1, the billing schedule and the lines of a
draft invoice, and what fulfilment does.
Skill: billing-operations, then rlm-business-apis (backdated-asset-lifecycle.md).
Scope: read only; do not change an org or a file. Draft invoices only: never post.
Proof: the schedule fields, the invoice amount for the period of the change, and how the
fulfilment plan for the amendment compares with the original. Cite the files you used and
mark anything you inferred.
```

**Paste (chat users):** `.cursor/skills/billing-operations/SKILL.md` and
`backdated-asset-lifecycle.md`.

**A good answer** says each order item gets billing schedules, the amendment gets its own
schedule linked to the original, a draft invoice bills the first period in proportion to
its days, and the fulfilment plan is created per activated order.

**Verify in the org:**

1. Open the +1 amendment order you activated in section 6.1, then the billing schedule
   of its item. Record category, start date, total and period amount.
2. Generate a **draft** invoice for that schedule (from the schedule record, or your
   facilitator runs the generate action for you). `[inferred]` The UI path varies; the
   API takes the schedule id, an invoice date and a target date.
3. Open the invoice and its lines. Match each line you use to the amendment’s billing schedule ID. Record the line
   period, amounts and any draft tax separately. Do not post.
4. Open **Fulfillment Plans** and find the plan whose source is your amendment order.
   Compare its status with the original order's plan.

<!-- shot: lab6 draft invoice line for the amendment -->

**Success:** you can explain the first invoice line's amount by days in the month.

**What to notice:** ask whether the original schedule's first invoice reflects the
amendment date.

**Stretch:** try to generate a second invoice for a schedule that is already invoiced, and
record the message.

## Debrief (5 min)

Bring your notes. Each pair names:

1. the gap between a skill and the org that surprised you most, with its record
2. one lifecycle claim you would verify before quoting it to a customer
3. one configuration you would need before a customer used amendments from the opportunity

**Take away:** a lifecycle number is a formula over a date, a term and a selling model.
Predict it, then check three places that can each disagree with it: the quote, the asset's
state periods, and billing. The org wins, and the gap goes in the notes.
