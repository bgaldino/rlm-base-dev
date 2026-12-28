# Lab 6: Advanced lifecycle (60 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** 6.1 to 6.4 need only the skill files and your training org in a browser
(`knowledge`): you make every change in the UI, except the uplift in 6.3 step 4, which needs
the Salesforce CLI and a signed-in org. An agent that runs the read-only queries
for you needs the Salesforce CLI and a signed-in org (`workstation`; those two parts of it are enough). The connected fixture path under **Before
you start** runs the transaction data harness, which needs the Salesforce CLI signed in to your training org, Python and the repository's files from a plugin install or a clone (`workstation`). The assets a facilitator
prepares are in [Workshop lab fixtures](lab-fixtures.md), which says what each of its
steps needs.

In this lab you reason about what happens to a sold asset after day one. You start with
an active subscription asset in your own training org and change it: add quantity,
remove quantity, cancel and renew it. For each change, predict the result with a skill,
make the change in the org, compare the quote, order, asset and billing records with
your prediction, and explain any gap. This lab changes your org: it creates quotes,
orders and draft invoices. It never posts an invoice.

**If you already work with Revenue Cloud,** go straight to the stretches if your
facilitator prepared their fixtures. They cover a change made in the middle of a ramp,
cancelling into a period that already has a draft invoice, and renewing a ramp.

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

The 60-minute plan has no setup slot: prepare these before the session but after Lab 4's
**Generate Invoices** run (otherwise that run drafts their schedules), or use the assets
your facilitator prepared on Infinitech.

- **Start with a one-year `QB-API-PROD` asset and a separate active term asset for
  cancellation.** Work in your own training org on the Infinitech
  account, as in every lab. **Manual path:** order and activate Additional API Prod
  (`QB-API-PROD`) and, on a separate line, Additional API (`QB-API`), quantity 1, USD,
  Term Annual. Leave QB-API's Type at Flex (the default) and record its price. The
  Amsterdam source order produced two distinct assets this way. If not preparing the
  records yourself, obtain the order, order item and asset IDs from the facilitator.
- **Connected fixture path:** use
  [txn-data-harness](../../../skills/txn-data-harness/SKILL.md) and the
  [workshop plan/run recipe](README.md#plan-and-run-a-harness-fixture). For the
  primary fixture use `QB-API-PROD`, USD / Term Annual, one annual term,
  `quantity: 1`, `discount: 0`, `count: 1`, and `target_stage: order_activated`,
  keeping the recipe's `period_boundary` and `billing_frequency`. Verify the plan is
  for Infinitech and stops at activation; run only after the attendee approves that
  scope. Locate the resulting asset and source order item in Salesforce. Use a
  separately approved one-asset fixture for cancellation, not the asset you will
  renew: `QB-API`, quantity 1, USD / Term Annual, `discount: 0`, `count: 1`,
  `target_stage: order_activated`. Its price comes from an attribute-based override
  (USD: Flex 10,000, Pre-Prod 12,000, Prod 15,000, Gov 8,500; Flex is the default).
  The recipe sets no attributes, so the default applies: a live 264 run priced the
  line at net 10,000 against its 15,000 list price. Confirm the net price before
  cancelling. This recipe prepares fixtures; it does not claim to execute the
  amendment, cancellation, or renewal. Use the named UI actions for those in both
  tracks.
- Write down the asset ID, its original activated order ID and order item ID, and the
  cancellation asset's ID and its source order item ID (6.2, 6.3 and 6.4 query them).
  Lab 3.1 is a ramp prediction, and
  [Lab 3.3](lab-3-quote-to-order.md#33-order-activate-amend-19-min) ends with an
  amendment quote. You do not need an amendment order from Lab 3. Create and activate
  the +1 amendment order in [section 6.1](#61-add-quantity-in-mid-term-15-min) and
  save its ID for [section 6.4](#64-how-billing-and-fulfilment-react-10-min).
- For the ramp-specific stretches only, use the seeded `TEST-SUB` ramp asset your
  facilitator prepared on Infinitech. Skip those stretches if there is none.
- **Chat assistant users:** paste the `SKILL.md` each exercise names, then paste any
  sub-file the assistant asks for. If the answer cites a file you did not paste, treat
  that part as `[inferred]` and paste the file.
- **Coding-agent users:** let the agent find the skills. If your agent is connected to the
  org (the Salesforce CLI signed in to it), add "on my org `<alias>`,
  read-only SOQL only" to the Ask, and make the changes
  yourself in the UI. The exceptions are the approved fixture run in **Before you
  start** and the one-field-pair update in 6.3 step 4.
- Name every quote, opportunity or note you create with the prefix `WS-LC`
  (Amend, Renew and Cancel name their quotes *Amendment Quote* and so on: rename them). Do not delete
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
much) and a fulfilment plan (the steps to deliver). An amendment gets its own schedule,
which links back to the original, and can get its own fulfilment plan. A draft invoice is billed from a schedule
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

**Paste (chat users):** `skills/asset-lifecycle-changes/SKILL.md` and
`amendments-and-attributes.md`.

**A good answer** prices the added unit for the days from your amendment date to the end
of the term, as a fraction of the year; says the line carries the added quantity only;
says the asset gets a new state period starting on the amendment date with the higher
quantity; says an upsell action is recorded; and says billing creates a separate schedule
for the amendment linked to the original.

**Verify in the org:**

1. Open the asset (App Launcher → **Assets**, or Account → **Assets**). Note the current state
   period's quantity (the asset's own Quantity stays empty), term end and unit
   price.
2. In the account's **Assets → Managed Assets** view, select the primary asset,
   choose **Amend**, set the predicted change date, and submit (see
   [Lab 3.3](lab-3-quote-to-order.md#33-order-activate-amend-19-min)).
3. In the resulting draft amendment quote, change the existing line's delta
   quantity from **0** to **1** and save. Wait for pricing, then record the line's
   quantity, start, end and total before creating the order.
4. Check the bill-to contact and address, choose **Create Order → Create Single
   Order**, open the draft order, and **Activate** it. Save the amendment order ID
   for 6.4. Do not reprice its quote after activation.
5. Back on the asset, open **Asset State Periods** and **Asset Actions**. Run:

   ```sql
   SELECT StartDate, EndDate, Quantity, Mrr
   FROM AssetStatePeriod WHERE AssetId = '<asset id>' ORDER BY StartDate
   ```

   ```sql
   SELECT Type, CategoryEnum, ActionDate, QuantityChange, MrrChange, ProductAmountChange
   FROM AssetAction WHERE AssetId = '<asset id>' ORDER BY ActionDate
   ```

<!-- shot: lab6 quote line of the amendment with quantity, dates and total -->

**Success:** you predicted the line total within a rounding cent, and you can say which
state period holds the higher quantity.

**Amsterdam check:** a USD 3,240 annual asset amended over 334 remaining days
priced at USD 2,964.82. State periods moved from quantity 1 / MRR 270 to 2 / 540,
and the action recorded an upsell. The future change was visible in the period
before the asset's current-quantity field changed; verify dates and quantities from
the periods.

**Stretch:** on the seeded `TEST-SUB` ramp asset (if your facilitator has one), amend in
year 1 and then look at the year 2 and year 3 state periods. Predict first whether the
extra quantity carries into them. The amendment quote has one line per year, each at
quantity 0.

<details>
<summary>Measured result: open after you predict</summary>

Adding 1 to the year 1 line only, 334 days before that year ends, priced at USD 329.42
(334/365 × 360). The periods went from 1 / 2 / 3 to 1 / 2 / 2 / 3: the extra unit ends with
year 1 and does not carry forward. To add it for the whole ramp, change each year's line
[Measured: 2026-12-27, 264, Enterprise scratch].

</details>

## 6.2 Remove quantity and cancel (15 min)

**Why:** a reduction and a cancellation produce credits, and credits are where finance
teams challenge numbers. You need to know the formula and when it takes effect.

**Ask:**

```text
Outcome: predict the quote line and credit for (a) removing 1 unit on <date a> and (b)
cancelling the whole asset on <date b>, for my selling model, and say what the asset
shows before and after the effective date.
Skill: asset-lifecycle-changes (prices-renewals-credits.md, cancel-swap-and-linking.md).
Scope: read only; do not change an org or a file. Asset for (a), the one amended in 6.1:
<product, quantity, unit price, term, selling model>. Asset for (b), the separate
cancellation asset: <product, quantity, unit price, term, selling model>.
Proof: the formula with my numbers, the sign and size of the quote line, the asset
quantity and end date after activation, and what happens to the billing schedule. Cite
the files you used and mark anything you inferred.
```

**Paste (chat users):** `skills/asset-lifecycle-changes/SKILL.md`,
`prices-renewals-credits.md` and `cancel-swap-and-linking.md`.

**A good answer** gives a negative line for the removed quantity, shows how the credit
follows from the unused part of the term for a term subscription (and from the billing
period for an evergreen one, and the whole price for a one-time sale), and separates the
*quote* amount from what the *invoice* later does.

**Verify in the org:**

1. On your amended asset, choose **Amend** with a future date later than 6.1
   (for example a month later). Set the new draft quote line's **Quantity** to
   **-1**, save, and record its priced amount before activation.
2. Create and activate the order, as in 6.1. Check the state periods and the asset action.
3. On the separate cancellation asset from [Before you start](#before-you-start) (or
   one the facilitator supplies; keep the amended asset for 6.3), choose
   **Cancel** with the future effective date you predicted. Output a quote. Let it
   price and save the quote total and line quantity **before activation**.
4. Create and activate the cancellation order. Record its ID. Compare the asset’s
   **Lifecycle End Date** and the quantities in **Asset State Periods** before and after
   the effective date. Do not rely on the Asset Quantity field.
5. In the [query pack](query-pack.md#advanced-lifecycle-lab-6), read the schedules
   linked to the cancellation **order**, not to its order item: for a reduction or a
   cancellation the schedule's item reference holds an `OrderItemDetail` ID, so a search by
   order item finds nothing. Then read the separate cancellation asset's **original**
   billing schedule by its source order item ID. Record the cancellation date and check
   the asset period boundary.
6. **Do not reprice or place the cancellation quote again after activation.** Use
   the captured quote, state periods and billing records to explain the result.

**Amsterdam check:** the later −1 priced at USD −2,689.64 and returned the future
period to quantity 1 / MRR 270. The separate cancellation priced at USD −7,534.25, and
the asset ended the day before the effective date.

**Scratch org check:** the same prices, and each credit got its own billing schedule: an
`Amendment` schedule for −2,689.64 and a `Cancellation` schedule for −7,534.25 that starts
on the effective date and points back to the original. The original schedule kept its
USD 10,000 total and recorded the effective date as its cancellation date
[Measured: 2026-12-27, 264, Enterprise scratch]. The Amsterdam check
reported no new schedule; it searched by order item, which does not find one.

<!-- shot: lab6 cancellation quote with negative line -->

**Success:** you predicted the sign and size of both credits and can say which date the
asset's end date takes.

**What to notice:** what happens on the asset when the effective date is in the future,
and which record holds the credit: the original schedule keeps its full total, and the
negative amount is on a schedule of its own. Compare with what the skill says.

**Stretch:** if your facilitator prepared an evergreen asset with a draft invoice in
its current period, cancel it with a date in that period. Predict what the invoice
does, then check (6.4 shows how).

<details>
<summary>Measured result: open after you predict</summary>

Cancelling a USD 35.00 monthly evergreen asset part-way through its billed month gave a
quote line of −35.00, the whole period. The existing draft stayed at 35.00. The next draft
run made a second invoice with a prorated credit of −19.19 (17 of 31 days), or −21.11 with
tax. The quote and the invoice do not show the same credit
[Measured: 2026-12-27, 264, Enterprise scratch].

</details>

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
takes, the formula, and how to see it on the quote line. Cite the files
you used and mark anything you inferred.
```

**Paste (chat users):** `skills/asset-lifecycle-changes/SKILL.md` and its
`prices-renewals-credits.md`, then `skills/pricing-setup/SKILL.md` and its
`price-revision-policies.md`.

**A good answer** says the renewal takes the asset's current quantity, prices at the
asset's last price unless a price revision policy is attached, and names where the policy
sits so you can look for it.

**Verify in the org:**

1. Open the source order line from **Before you start**, the original activated order's
   item (not the +1 or −1 amendment lines), and record its ID. Check its price revision
   policy on the record or with this query:

   ```sql
   SELECT Id, PriceRevisionPolicyId FROM OrderItem WHERE Id = '<retainedSourceOrderItemId>'
   ```

2. In **Managed Assets** select the retained asset and choose **Renew**. Use
   **Automatic Renewal** for the existing term, then verify the draft quote starts
   the day after the asset ends, and record the renewal quote ID. Do not override dates
   unless the exercise calls for it. Renew an asset once: the list
   [doesn't say that an asset already has a renewal](../../../skills/troubleshooting/references/feature-and-transaction-errors.md#the-managed-assets-list-renews-an-asset-a-second-time-without-a-remark)
   and can make a second quote.
3. Record the quote line's quantity, dates, amount and policy using the
   [renewal-line query](query-pack.md#advanced-lifecycle-lab-6). Inspect pricing
   details if available. A populated policy alone does not prove uplift, and a
   blank unit-price display is not zero; read the priced line total as well.
4. To see the uplift case, set **Price Revision Policy** to *QB Flat Uplift* and **Unit
   Price Uplift** to 5 on the same draft renewal quote line. The seed loads this policy but
   attaches it to no line, so without this step every renewal shows the no-uplift case.
   **The UI cannot save it**: the line editor does not show the two fields, and the line's
   record page asks for a *Sales Price* and then refuses one, because the line has quote
   line detail records. Use the Salesforce CLI, and approve this one write yourself:

   ```bash
   sf data query --target-org <alias> -q "SELECT Id FROM PriceRevisionPolicy WHERE Name = 'QB Flat Uplift'"
   ```

   ```bash
   sf data update record --target-org <alias> -s QuoteLineItem -i <renewalQuoteLineId> -v "PriceRevisionPolicyId=<policyId> UnitPriceUplift=5"
   ```

   The update alone changes no price. Choose **Reprice All** on the quote, then record the
   line total again. Without the CLI, compare your prediction with the check below.
5. Optional: activate the renewal and check the asset's lifecycle end date and the last
   state period.

<!-- shot: lab6 renewal quote line with uplift fields -->

**Success:** you can say, from a record, why uplift is or is not on your renewal.

**Amsterdam check:** automatic renewal started the day after term end at quantity
1 and USD 3,240 for the new year. Both the source order item and renewal line had
no price revision policy.

**Scratch org check:** the same no-uplift result, and after step 4 and Reprice All the line
total went from USD 3,240 to 3,402.00, the 5 % uplift
[Measured: 2026-12-27, 264, Enterprise scratch]. The Quote Summary shows the
uplift as a discount of −5 %, and the line's own unit net price stays blank: read the line
total.

**Stretch:** on the seeded `TEST-SUB` ramp asset (if your facilitator prepared one),
renew with a ramp option **before** its term ends, and look at
the price of the first segment. Ask the `ramped-quotes` skill what it expects. In the
**Renew** dialog choose *Override Renewal Term*, set the start date, tick **Create a ramp
schedule** and set the segment type and duration.

<details>
<summary>Measured result: open after you predict</summary>

Every new segment priced at **0**. The quote also credited what was left of the old ramp,
so its total was negative (USD −2,129.42 for the 1 / 2 / 3 ramp, renewed for 36 months from
31 days into its first year) [Measured: 2026-12-27, 264, Enterprise scratch]. Do not send such a
quote to a customer.

</details>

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

**Paste (chat users):** `skills/billing-operations/SKILL.md` and
`backdated-asset-lifecycle.md`.

**A good answer** says each order item gets billing schedules, the amendment gets its own
schedule linked to the original, a draft invoice bills the charge eligible for the
schedule’s cadence, and activation can create a separate fulfilment plan.

**Verify in the org:**

1. Open the +1 amendment order you activated in section 6.1, then its billing schedule. Record the schedule ID, category, start date, total and period amount.
2. On the Infinitech account, use **Generate Invoices** with **Status = Draft** and a
   target date that makes the amendment schedule eligible: on or after its start date (the
   dialog starts from today's UTC date, which is too early). The action can also draft
   other ready schedules on Infinitech (for example your Lab 5 and earlier Lab 6
   orders); that is expected, which is why the next step matches by schedule ID.
3. Match the draft line by the exact amendment schedule ID. Record charge, draft
   tax and line amount separately; **do not** use the account invoice total as the
   amendment amount. Do not post.
4. Use the fulfilment-plan query in the [query pack](query-pack.md#fulfilment) with both original and amendment order IDs.
   QB-API-PROD has no decomposition rule in the seed, so expect no fulfilment steps for its
   lines on either order; QB-API lines decompose (see Lab 5 T3).
   Compare plan state and source identity. The lab tests independent evidence, not
   whether every amendment enqueues manual fulfilment.

**Amsterdam check:** the +1 order created an `Amendment` schedule linked to the
original and its own Completed fulfilment plan. The matched draft line charged
USD 2,964.82 before tax (USD 296.48 tax, USD 3,261.30 line total), even though the
draft invoice included other schedules. A second org gave the same figures
[Measured: 2026-12-27, 264, Enterprise scratch].

<!-- shot: lab6 draft invoice line for the amendment -->

**Success:** you can explain the matched line's charge from its schedule and cadence,
and distinguish its draft tax from the charge. For the annual fixture, compare with
the remaining-term proration from 6.1 rather than assuming a monthly bill.

**What to notice:** ask whether the original schedule's first invoice reflects the
amendment date. It does not: in the same draft, the original schedules of the amended and
the cancelled asset still billed their full first period (USD 3,240 and 10,000), and each
change bills on its own schedule from its own date
[Measured: 2026-12-27, 264, Enterprise scratch].

**Stretch:** try to generate a second invoice for a schedule that is already on a draft, and
record what happens. Expect no refusal: the run starts with the usual message, adds no line
and no invoice, and logs no error [Measured: 2026-12-27, 264, Enterprise scratch].
Count the invoice lines before and after; the message proves nothing.

## Going further

- **Approval on an amendment.** If a rep adds units at a 30 % discount on an amendment
  quote, does the shipped approval fire, and does the price change? Predict both with
  advanced-approvals and pricing-procedures, then try it on a second amendment of your 6.1
  asset. Measured result: the approval level rose to 2 (Director) and the submission
  opened a work item, but the line stayed at its **undiscounted** price, also after
  Reprice All [Measured: 2026-12-27, 264, Enterprise scratch]. The procedure's
  manual-discount steps skip lines priced from the last transaction, while the level reads
  the discount as typed. Someone approves a discount the customer does not get, so check the net price
  before you submit. Changing the price of units already sold is a price amendment
  (asset-lifecycle-changes → `lifecycle-recipes.md`).
- **How a ramp or a bundle is assetized.** Ask asset-lifecycle-changes and ramped-quotes
  whether a three-year ramp gives one asset per product or one per segment, and whether
  each bundle component gets its own asset or only the root. Check on the `TEST-SUB` ramp
  asset if your facilitator prepared one. Measured result: one asset for the ramp, with one
  state period per year; one asset for every component of the bundle
  [Measured: 2026-12-27, 264, Enterprise scratch].

## Debrief (5 min)

Bring your notes. Each pair names:

1. the gap between a skill and the org that surprised you most, with its record
2. one lifecycle claim you would verify before quoting it to a customer
3. one configuration you would need before a customer used amendments from the opportunity

**Take away:** a lifecycle number is a formula over a date, a term and a selling model.
Predict it, then check three places that can each disagree with it: the quote, the asset's
state periods, and billing. The org wins, and the gap goes in the notes.
