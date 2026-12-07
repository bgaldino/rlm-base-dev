# Lab 3: Quote to asset: ramps, approvals and the first amendment (60 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

Multi-year deals, sign-off rules and mid-term changes are where Revenue Cloud projects get
hard. This lab takes one quote each way through them: a three-year ramp with compounding
uplift, an approval driven by both discount and payment terms, and an order taken to an
asset and amended. Each step is something you may have done before; the point here is to
**predict the outcome with a skill first**, then compare, and to understand the mechanism
well enough to explain the edge cases to a customer.

Work alone, in your own org, on the **Infinitech** account. Keep your activated order and
its asset: Lab 4 and Build from the plan (Track C) build on them.

**By the end you can:**

- explain group ramps versus line ramps, and Standard versus Compound uplift, with numbers
- say which approval chains a quote will start, why, and what the shipped approval cannot
  express without build work
- predict where an amendment's dates and prices land, and name the one thing you must not
  do to a lifecycle quote

| Min | Block |
|---|---|
| 0–8 | Facilitator demo (connected agent) and brief |
| 8–25 | 3.1 Build a Compound group ramp |
| 25–40 | 3.2 Advanced Approvals: discount plus payment terms |
| 40–55 | 3.3 Order, activate, amend |
| 55–60 | Debrief. Confirm you have an activated Infinitech order |

If you are behind at minute 40, skip the stretch in 3.2 and go to 3.3.

## Background

**Ramps.** A ramp splits a term into segments with their own price or quantity. Revenue
Cloud has two kinds. A **group ramp** puts each period in its own quote line group; the
group holds the uplift mode, so uplift can compound. A **line ramp** splits a single line
into ungrouped segments; with no group there is nowhere to hold the mode, and the shipped
pricing procedure applies no unit-price uplift to line ramps at all (ramped-quotes, "Group
ramp vs line ramp"). **Standard** uplift applies each year's percentage to the first-year
price; **Compound** applies it to the previous year's price. A ramp's segments share a
`RampIdentifier` per product: that is how the platform, and your queries, know they belong
together.

**Approvals.** The shipped quote approval is built on Advanced Approvals (Flow
Orchestration). A pricing overlay sets each line's approval level from its discount on
every reprice; the quote takes the highest line's level. An orchestration then starts a
**Discount chain** (Manager → Director → VP, cumulative to the level) and, separately, a
**Finance chain** for payment terms other than Net 30. Level 0 with Net 30 skips approval.
The bands are fixed in the overlay, and the approver groups ship with no members, so on a
training org the admin reviews (advanced-approvals, "What this repo ships").

**Assets and amendments.** Activating an order creates assets, with state periods that record quantity and
value over time. The asset's own `Quantity` stays empty. Read quantity from the state
periods: the skill records `CurrentQuantity` still showing the old quantity after an
amendment was activated. Amend, renew and cancel act on the
asset, not on the original quote, and produce **lifecycle quotes**: an amendment quote
carries delta lines co-termed to the asset, and its account sits in `QuoteAccountId`.
Where the delta's price comes from depends on the asset's `PricingSource`
(asset-lifecycle-changes → `change-policy-mapping.md`). Once a lifecycle order is
activated, repricing its quote rewrites prices to 0.

## 3.1 Build a Compound group ramp (17 min)

**Why:** "5 % then 3 %" is ambiguous until you say Standard or Compound. Customers'
contracts usually mean compound; a demo built Standard is wrong by a few dollars a year,
which is enough to lose the room.

**Ask:**

```text
Use the ramped-quotes skill (ui-group-ramp.md, compound-uplift.md, pitfalls.md). Tell me
how to build a 3-year Annual group ramp on one Term Annual product with 0/5/3% uplift,
Compound, and what NetUnitPrice each year should show for a 360 list price, under
Compound and under Standard. Name the pitfalls a first-time builder hits in the UI. Read
only, do not change an org or any file. Cite the files you used, tag claims and mark
anything inferred.
```

**Paste (chat users):** `ramped-quotes/SKILL.md`, then `ui-group-ramp.md` and
`compound-uplift.md`.

**Product:** *QuantumBit Subscription* (`TEST-SUB`), USD 360, Term Annual.

**Do it:**

1. Infinitech → Opportunities → New → Create Quote.
2. In the line editor choose **Create Ramp Schedule**: Segment Type Annual, start today,
   duration 36.
3. Set **Trial Segment = No**. It defaults to Yes and adds a free 30-day segment.
4. Set uplift 0 / 5 / 3.
5. Actions → **Edit Ramp Schedule** → Ramp Uplift Type **Compound**.
6. On the Year 1 row: Actions → Browse Catalogs → QuantumBit Software → **Subscription** →
   QuantumBit Subscription, and choose **Current and Subsequent Segments**.
7. Finish with **Reprice All**. Do not stop at a System reprice.

![Quote with the 3 Year Ramp Schedule group and Year 1, Year 2, Year 3 segments](img/lab3-ramp-schedule-segments.png)
*The quote line editor after Create Ramp Schedule: one ramp group with three yearly segments. Add the product to each segment as described above.*

<!-- shot UNRESOLVED: Compound uplift and priced segment lines (360/378/389.34) not captured -->


**Verify:**

```sql
SELECT SegmentName, RampIdentifier, SegmentIdentifier, RampUpliftType, UnitPriceUplift,
       ApplUnitPriceUpliftPct, NetUnitPrice, PriceWaterfallIdentifier, QuoteLineGroup.Name
FROM QuoteLineItem WHERE QuoteId = '<quoteId>' ORDER BY StartDate
```

**Success:** three segment lines sharing one `RampIdentifier`, and a NetUnitPrice per year
that matches your Compound prediction.

**What to notice:** if every year shows the same price, the quote was priced by a System
reprice, which prices only what changed. Reprice All forces every line. That distinction
comes back in every lifecycle quote.

**Stretch:** switch the type to Standard, Reprice All, and compare. Then ask the skill:
what happens to this ramp at renewal, and why is amending an API-built ramped bundle with a
one-time or evergreen child a known limitation (`bundle-children-lifecycle.md`)?

## 3.2 Advanced Approvals: discount plus payment terms (15 min)

**Why:** a customer's sign-off matrix rarely has one dimension. Seeing two chains start
from one submission shows how the shipped approval composes them, and where a third
dimension (margin, deal size) would have to plug in.

**Ask:**

```text
Use the advanced-approvals skill (SKILL.md "What this repo ships", actions-and-objects.md,
matrix-modeling.md). On my quote, predict which approval level and chains fire for a 20%
line discount with Payment Terms Net 60, who can review them on this org, and what Recall
does. Then say what I would have to build to add a margin dimension. Read only. Cite
files, tag claims, mark inferred.
```

**Paste (chat users):** `advanced-approvals/SKILL.md` and `actions-and-objects.md`.

**Do it on a fresh one-line quote, not the ramp:**

1. Add *QuantumBit Generative AI License* (`QB-GEN-AI-LIC`), quantity 10.
2. Give the line a 20 % discount and **Reprice All** *before* you submit: the level is
   written by pricing, so an unpriced discount has no level.
3. In Quote Information set Payment Terms to **Net 60**.
4. Use the **Submit for Approval** quick action.
5. Review as the approval admin: Approvals app → Review Pending Approvals.

![Approval Work Items for the quote: Discount and Finance chains, both assigned to Manager](img/lab3-quote-approvals-tab.png)
*The quote's Approvals tab after submission: one work item per chain (Discount and Finance). Approved items show the reviewer and date; recalled items stay listed.*

**Verify:**

```sql
SELECT RLM_Approval_Level__c, RLM_Approval_Status__c, RLM_Payment_Terms__c FROM Quote WHERE Id = '<q>'
SELECT Id, Status, SubmittedBy.Name FROM ApprovalSubmission WHERE RelatedRecordId = '<q>' ORDER BY CreatedDate
SELECT Id, Status, ApprovalChainName, AssignedToId FROM ApprovalWorkItem WHERE RelatedRecordId = '<q>' ORDER BY CreatedDate
```

**Success:** your predicted level and the number of work items match the org.

**What to notice:** the payment term on the quote is a custom field the approval reads; it
is not linked to the billing PaymentTerm records you will see in Lab 4. Ask yourself which
of the two a customer means by "Net 60".

**Stretch:** change the discount to 30 %, Reprice All, resubmit, and watch the Discount
chain lengthen. Or reject one work item and resubmit.

## 3.3 Order, activate, amend (15 min)

**Why:** the first amendment is where an implementation's assumptions meet the platform.
Co-terming, where the delta's price comes from, and what the asset records are all
decided here.

**Ask:**

```text
Use the asset-lifecycle-changes skill (SKILL.md Quick Rules, change-policy-mapping.md,
verification.md). I will order my approved quote, activate it and amend the asset by +2
units today. Tell me what must be true for activation to succeed, the amendment line's
start and end dates, where its price comes from (read the asset's PricingSource), what the
asset state periods will show afterwards, and what I must not do after activation. Read
only. Cite files, tag claims, mark inferred.
```

**Paste (chat users):** `asset-lifecycle-changes/SKILL.md`, and `verification.md` if asked.

**Do it:**

1. From the approved quote choose **Create Order**.
2. Open the order and **Activate**. If activation fails, check the account has addresses
   and a bill-to contact.
3. Infinitech → **Managed Assets** → select the asset → **Amend** → quantity +2 → Submit.

![Infinitech Assets tab with the Managed Assets list and the Amend, Renew and Cancel actions](img/lab3-managed-assets-amend.png)
*Managed Assets on the account's Assets tab: the order's assets, with Amend, Renew and Cancel above the list.*

**Verify:**

```sql
SELECT Id, Status, EffectiveDate FROM Order WHERE AccountId = '<acct>' ORDER BY CreatedDate DESC
SELECT Id, Name, CurrentQuantity, CurrentMrr, PricingSource, LifecycleStartDate, LifecycleEndDate, Product2.StockKeepingUnit
  FROM Asset WHERE AccountId = '<acct>'
SELECT Id, AccountId, QuoteAccountId FROM Quote WHERE Id = '<amendQuote>'
SELECT Quantity, StartDate, EndDate, NetUnitPrice, QuoteAction.Type FROM QuoteLineItem WHERE QuoteId = '<amendQuote>'
SELECT AssetId, StartDate, EndDate, Quantity, Mrr FROM AssetStatePeriod
  WHERE Asset.AccountId = '<acct>' ORDER BY AssetId, StartDate
```

**Success:** the order is Activated, an asset exists, and the amendment quote has
`QuoteAccountId` set and a +2 line ending on the asset's end date, priced as you
predicted.

**Do not** reprice a lifecycle quote after its order is activated: it reprices to 0.

**What to notice:** the delta's price. If the asset's `PricingSource` is
`LastTransaction`, added units take the asset's last net price and do not re-band on the
new total. A customer whose contract says "additional units at the then-current volume
tier" needs a procedure change, and that is a plan decision, not a defect.

**Stretch:** order and activate the ramp from 3.1 and compare its asset state periods with
the ramp segments. One asset per product, or one per segment? And for a bundle: does each
component get its own asset, or only the root?

## Going further

- **Cancel versus amend down.** Ask asset-lifecycle-changes how the quote credit and the
  invoice credit differ for a Term Defined line and an Evergreen line (Quick Rule 6), then
  predict both for your asset. Who in the customer's finance team cares about the
  difference?
- **Renewal with uplift.** Ask what must be set on the new-sale line for a renewal to carry
  a 5 % uplift (`change-policy-mapping.md`, renewal row). Was it set on your Lab 3 lines?
  What would the renewal of your asset be priced at today?
- **Approval on an amendment.** If a rep adds units at a 30 % discount on an amendment
  quote, does the shipped approval fire? Predict, then try it on a second amendment.

## Debrief (5 min)

- Which of your predictions did the org change?
- Name one trap from the skills that you would not have found without reading them.
- Which commercial term in your current project would you now test on an amendment before
  promising it?

**Take away:** compounding needs a group ramp and a Reprice All; approvals compose chains
from levels pricing writes; an amendment co-terms to the asset and prices the delta from
the asset's pricing source; and a lifecycle quote is never repriced after activation.
