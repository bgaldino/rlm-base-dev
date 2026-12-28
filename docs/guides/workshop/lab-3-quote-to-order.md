# Lab 3: Quote to asset: ramps, approvals and the first amendment (60 min)

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** 3.1, 3.3 and the browser path of 3.2 need only the skill files and your
training org in a browser (`knowledge`). The connected-agent path of 3.2 creates its quote
with the transaction data harness, which needs the Salesforce CLI signed in to your training org, Python and the repository's files from a plugin install or a clone (`workstation`).

Multi-year deals, sign-off rules and mid-term changes are where Revenue Cloud projects get
hard. This lab takes you through them: a prediction for a three-year ramp with compounding
uplift, an approval driven by both discount and payment terms, and an order taken to an
asset and amended. Each step is something you may have done before; the point here is to
**predict the outcome with a skill first**, then compare, and to understand the mechanism
well enough to explain the edge cases to a customer.

Work alone, in your own org, on the **Infinitech** account. Keep your activated order:
Labs 4 and 5 build on it.

**By the end you can:**

- explain group ramps versus line ramps, and Standard versus Compound uplift, with numbers
- say which approval chains a quote will start, why, and what the shipped approval cannot
  express without build work
- predict where an amendment's dates and prices land, and name the one thing you must not
  do to a lifecycle quote

| Min | Block |
|---|---|
| 0–8 | Facilitator demo (connected agent) and brief |
| 8–18 | 3.1 Predict a Compound group ramp |
| 18–36 | 3.2 Advanced Approvals: discount plus payment terms |
| 36–55 | 3.3 Order, activate, amend |
| 55–60 | Debrief. Confirm you have an activated Infinitech order |

If you are behind at minute 36, skip the stretch in 3.2. Start 3.3 only after approval,
or use a facilitator’s approved training quote or prepared order for a walkthrough.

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
training org the admin reviews (advanced-approvals, "What the repo ships").

**Assets and amendments.** Activating an order creates assets, with state periods that record quantity and
value over time. The asset's own `Quantity` stays empty. Read quantity from the state
periods: `CurrentQuantity` is only the period covering today, so an amendment dated ahead
doesn't show in it yet. Amend, renew and cancel act on the
asset, not on the original quote, and produce **lifecycle quotes**: an amendment quote
carries delta lines co-termed to the asset, and its account sits in `QuoteAccountId`.
Where the delta's price comes from depends on the asset's `PricingSource`
(asset-lifecycle-changes → `change-policy-mapping.md`). Once a renewal or cancellation
order is activated, repricing its quote rewrote prices to 0 (measured); treat other
lifecycle shapes the same until measured.

## 3.1 Predict a Compound group ramp (10 min)

**Why:** "5 % then 3 %" is ambiguous until you say Standard or Compound. Customers'
contracts usually mean compound; a demo built Standard is wrong by a few dollars a year,
which is enough to lose the room.

This section is a prediction exercise: you do not build the ramp in your org. You check
your prediction against a real priced ramp below.

**Ask:**

```text
Use the ramped-quotes skill (ui-group-ramp.md, compound-uplift.md, pitfalls.md). Tell me
how to build a 3-year Annual group ramp on one Term Annual product with 0/5/3% uplift,
Compound, and what NetUnitPrice each year should show for a 360 list price, under
Compound and under Standard. Name the pitfalls a first-time builder hits in the UI. Read
only, do not change an org or any file. Cite the files you used, tag claims and mark
anything inferred.
```

**Paste (chat users):** `ramped-quotes/SKILL.md`, then `ui-group-ramp.md`,
`compound-uplift.md` and `pitfalls.md`.

**Product:** *QuantumBit Subscription* (`TEST-SUB`), USD 360, Term Annual.

**Check your prediction:**

1. Write down your three yearly prices for Standard and for Compound.
2. Compare the Standard ones with the priced ramp below.
3. Check the calculated Compound result after you predict: **360 / 378 / 389.34**
   (Year 3 = 378 × 1.03). The screenshot shows the observed Standard result,
   **360 / 378 / 370.80**; it does not verify Compound in your org.

![Quote with a ramp schedule group and its yearly segments](img/lab3-ramp-schedule-segments.png)
*A quote after Create Ramp Schedule: one ramp group with a segment per year. The line editor names the segments "Year 1", "Year 1 - Year 2" and "Year 1 - Year 3".*

![A priced ramp: Year 1, Year 2 and Year 3 lines at 360, 378 and 370.80](img/lab3-ramp-priced-segments.png)
*A priced ramp quote (TEST-SUB, Term Annual, uplift 0 / 5 / 3, Standard).*

**Success:** your Standard prices match the image, and you can explain why Compound Year 3
is higher.

**What to notice:** if every year shows the same price, the quote was priced by a System
reprice, which prices only what changed. Reprice All forces every line. That distinction
comes back in every lifecycle quote.

**Stretch:** ask the skill what happens to this ramp at renewal, and why amending an
API-built ramped bundle with a one-time or evergreen child is a known limitation
(`bundle-children-lifecycle.md`). To build a ramp yourself after the workshop, follow
`ramped-quotes/references/ui-group-ramp.md`.

## 3.2 Advanced Approvals: discount plus payment terms (18 min)

**Why:** a customer's sign-off matrix rarely has one dimension. Seeing two chains start
from one submission shows how the shipped approval composes them, and where a third
dimension (margin, deal size) would have to plug in.

**Ask:**

```text
Use the advanced-approvals skill (SKILL.md "What the repo ships", actions-and-objects.md,
matrix-modeling.md). On my quote, predict which approval level and chains fire for a 20%
line discount with Payment Terms Net 60, who can review them on this org, and what Recall
does. Then say what I would have to build to add a margin dimension. Read only. Cite
files, tag claims, mark inferred.
```

**Paste (chat users):** `advanced-approvals/SKILL.md`, `actions-and-objects.md` and
`matrix-modeling.md`.

**Before you start:** your login must be a member of the **Manager** public group to
review the work items; the facilitator adds it (see the README's facilitator prep).

**Create the starting quote one of two ways:**

- **Browser/UI:** On the Infinitech account, create a new opportunity and quote. Add
  *QuantumBit Generative AI License* (`QB-GEN-AI-LIC`), quantity 10, Term Annual in USD
  (Browse Catalogs first asks for a price book: keep *Standard Price Book*).
  Set a 20% line discount and save: choose *Discount (Percentage)* as the discount
  type before you type 20.
- **Connected agent:** Use the [planned one-quote harness fixture](README.md#plan-and-run-a-harness-fixture).
  Open the manifest's quote ID in Salesforce. Confirm the SKU, selling model,
  quantity, net price and that there is no order. If the harness discount did not
  produce the expected level when repriced, use the line editor to set the 20%
  discount, save and retry the pricing check. Do not create a second quote unless
  you have accounted for any record already created.

**Continue in Salesforce for either path:**

1. Record the quote ID. Predict the Discount and Finance chains before you submit.
2. Use **Reprice All** *before* submission and check the approval level: pricing
   writes it. Verify the discount from the net price and level, not just a
   populated discount field.
3. In Quote Information set Payment Terms to **Net 60**.
4. Use the **Submit for Approval** quick action (in the quote's **Show more actions** menu).
5. Open the **Approvals** app from the App Launcher → **Review My Approval Work Items**, or
   the quote's own **Approvals** tab. Have a permitted reviewer approve each required item
   for this quote. Reload the page to see new items and decisions; the list does not
   refresh by itself. If the assigned view is empty, the
   training admin can switch the **Approval Work Items** list to **All Approval Work
   Items**, find this quote's two items, and open each item's **Review** action. This
   worked in Amsterdam even though the quote's Approvals tab initially showed no
   work items. If Review is unavailable or refused, ask the facilitator; do not
   bypass approval or change queue membership.
6. Run the checks below. Continue to 3.3 only when both chains are complete and
   the quote’s custom approval status is **Approved**.

![Approval Work Items for the quote: Discount and Finance chains, both assigned to Manager](img/lab3-quote-approvals-tab.png)
*The quote's Approvals tab after submission: one work item per chain (Discount and Finance). Approved items show the reviewer and date; recalled items stay listed.*

**Verify:**

```sql
SELECT RLM_Approval_Level__c, RLM_Approval_Status__c, RLM_Payment_Terms__c FROM Quote WHERE Id = '<q>'
SELECT Id, Status, SubmittedBy.Name FROM ApprovalSubmission WHERE RelatedRecordId = '<q>' ORDER BY CreatedDate
SELECT Id, Status, ApprovalChainName, AssignedToId FROM ApprovalWorkItem WHERE RelatedRecordId = '<q>' ORDER BY CreatedDate
```

**Expected result:** 20% gives approval level 1, so the Discount chain needs the Manager
step only; Net 60 also starts the Finance chain. You get two work items, both assigned to
the **Manager** group. The quote's net is 1,199.92 (10 × `QB-GEN-AI-LIC` at 149.99,
20% off).

**Success:** your predicted level and work items match, both chains are complete, and
`RLM_Approval_Status__c` is `Approved`.

**What to notice:** the payment term on the quote is a custom field the approval reads; it
is not linked to the billing PaymentTerm records you will see in Lab 4. Ask yourself which
of the two a customer means by "Net 60".

**Stretch (on a separate quote only, never the one you take into 3.3):** change the
discount to 30 %, Reprice All, submit, and watch the Discount chain lengthen. Or reject
one work item on that separate quote and resubmit.

## 3.3 Order, activate, amend (19 min)

**Why:** the first amendment is where an implementation's assumptions meet the platform.
Co-terming, where the delta's price comes from, and what the asset records are all
decided here.

**Ask:**

```text
Use the asset-lifecycle-changes skill (SKILL.md Quick Rules, change-policy-mapping.md,
verification.md). I will order my approved quote, activate it, then open a +2 amendment
quote for the asset today without ordering it. Tell me what must be true for activation
to succeed, the amendment line's start and end dates, where its price comes from (read the
asset's PricingSource), what the asset state periods show while the amendment is only a
quote, and what I must not do after activation. Read only. Cite files, tag claims, mark
inferred.
```

**Paste (chat users):** `asset-lifecycle-changes/SKILL.md` and `change-policy-mapping.md`,
and `verification.md` if asked.

**Do it:**

1. Confirm `RLM_Approval_Status__c = Approved` on your 3.2 quote. In Quote Details,
   confirm **Bill To Contact** and the billing address are set (the flow
   `RLM_Update_Quote_Billing_Info_From_Opportunity_Account` normally fills them from the
   first Contact on the account and the account's billing address; set them if empty)
   before selecting **Create Order**.
   The Amsterdam order action stopped at preflight when the contact was missing.
   Choose **Create Single Order**, finish, and record the original order ID.
2. Open the draft order and choose **Activate**; confirm when prompted. Wait until
   the order shows **Activated**.
3. Open the same account → **Assets** → **Managed Assets**. Record the asset
   ID and confirm the license row is selected. The list shows lifecycle dates in your
   user's time zone, so an end date can read one day off from the query. Choose **Amend**,
   enter the date in **Set Amendment Date**, and submit. This opened a draft amendment quote with quantity 0 in Amsterdam.
4. In that draft's line editor, change the existing line's **Quantity** from 0 to 2
   and save. Wait for pricing, then record the +2 quote ID. Do not create an amendment
   order here.

![Infinitech Assets tab with the Managed Assets list and the Amend, Renew and Cancel actions](img/lab3-managed-assets-amend.png)
*Managed Assets on the account's Assets tab: the order's assets, with Amend, Renew and Cancel above the list.*

**Verify:** `<originalOrderId>` is the order ID from step 1 and `<licenseAssetId>` the
asset ID from step 3.

```sql
SELECT Id, Status, EffectiveDate FROM Order WHERE Id = '<originalOrderId>'
SELECT Id, Name, CurrentQuantity, CurrentMrr, PricingSource, LifecycleStartDate, LifecycleEndDate, Product2.StockKeepingUnit
  FROM Asset WHERE Id = '<licenseAssetId>'
SELECT Id, AccountId, QuoteAccountId FROM Quote WHERE Id = '<amendQuote>'
SELECT Quantity, StartDate, EndDate, NetUnitPrice, QuoteAction.Type FROM QuoteLineItem WHERE QuoteId = '<amendQuote>'
SELECT AssetId, StartDate, EndDate, Quantity, Mrr FROM AssetStatePeriod
  WHERE AssetId = '<licenseAssetId>' ORDER BY StartDate
```

**Success:** the order is Activated, an asset exists, and the amendment quote has
`QuoteAccountId` set and a +2 line ending on the asset's end date, priced as you
predicted.

**Handoff:** keep the original activated order ID for Labs 4 and 5. The asset ID is for
the Lab 3.3 checks only. The +2 amendment is a quote only; keep its ID for read-only
inspection.

**Do not** reprice a lifecycle quote after its order is activated: renewals and
cancellations repriced to 0 (measured); treat other shapes the same until measured.

**What to notice:** the delta's price. If the asset's `PricingSource` is
`LastTransaction`, added units take the asset's last net price and do not re-band on the
new total. A customer whose contract says "additional units at the then-current volume
tier" needs a procedure change, and that is a plan decision, not a defect.

**Stretch:** how a ramp or a bundle is assetized is in
[Lab 6, Going further](lab-6-advanced-lifecycle.md#going-further).

## Going further

- **Renewal with uplift.** Ask what must be set on the new-sale line for a renewal to carry
  a 5 % uplift (`change-policy-mapping.md`, renewal row). Was it set on your Lab 3 lines?
  What would the renewal of your asset be priced at today?
- **Approval on an amendment, and ramp assets.** See
  [Lab 6, Going further](lab-6-advanced-lifecycle.md#going-further).

## Debrief (5 min)

- Which of your predictions did the org change?
- Name one trap from the skills that you would not have found without reading them.
- Which commercial term in your current project would you now test on an amendment before
  promising it?

**Take away:** compounding needs a group ramp and a Reprice All; approvals compose chains
from levels pricing writes; an amendment co-terms to the asset and prices the delta from
the asset's pricing source; and a lifecycle quote is never repriced after activation.
