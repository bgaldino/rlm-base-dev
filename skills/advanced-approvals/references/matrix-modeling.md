# Modeling a Sign-Off Matrix

Read this when turning an approval policy into Advanced Approvals. Parent:
[advanced-approvals](../SKILL.md).

## 1. Write the matrix down as levels

List each dimension and its thresholds as levels 0–N, where 0 means no approval (the thresholds
below are illustrative, not a recommended policy). A money threshold stated in one currency
on a build with two currencies needs a decision: convert each quote's amount at a stated
rate and compare in the threshold's currency, or state a threshold per currency and compare
in the quote's own; record the rate and its date [inferred, not measured]. Illustrative levels:

| Dimension | Level 1 | Level 2 | Level 3 | Measured on |
|---|---|---|---|---|
| Discount (per line) | > 7% | > 15% | > 25% | each line |
| Blended margin | < 55% | < 50% | < 45% | the quote |
| Net value | — | > $2M | > $8M | the quote |
| Other triggers | a manually overridden line price; any non-catalog line | quote validity longer than 30 days | — | line or quote |

Two policy rules decide the shape:
- **If several levels trigger, the highest applies:** compute one level per dimension, then
  take the maximum.
- **A level usually also needs the levels below it:** the levels form a serial chain.

Every percentage also needs a base. "Discount > 15%" can be measured off list price, or off
a standard price that already includes contract, bundle or volume pricing; the same line can
land on different levels under each. That is a modeling decision the source must state; if
it doesn't, ask and record the answer. §2 shows what the shipped level measures.

A deal-size threshold needs a base too once amendments go through approval: the change, or
the contract value after it.
- **An amendment quote carries the change.** Its lines carry a delta quantity, and a
  negative delta is priced from prior sale prices [Help: `ind.qocal_amend_assets`]. A price
  amendment has a delta quantity of zero; its total is a prorated credit for the old price
  plus a charge for the new one, rolled up to the line and subtotal
  [Help: `ind.qocal_field_and_pricing_amendments`]. On a QuantumBit build, an amend +1 root
  line priced at +1 × net unit and an amend −1 line at −1 × net unit
  [Measured: 2026-11-05, 264, recorded in `asset-lifecycle-changes` → `verification.md`].
  So a threshold on the quote's own totals measures the change, and a reduction can be
  negative.
- **The quote holds no contract-value field.** Its fields in the repo's ERD include
  `ContractId` but no contract value [Repo: `python scripts/ai/query_erd.py describe Quote`];
  `OriginalActionType` says which action created it (`Amend`, `Cancel`, `Renew`, `Transfer`)
  [Dev guide: `quote-and-order-capture-fields-on-quote`]. Swap, upgrade and downgrade quotes
  leave it blank [Repo: `skills/rlm-business-apis/references/backdated-asset-lifecycle.md`], so
  a threshold keyed on `OriginalActionType = Amend` misses them. A threshold on the value after the
  change has to be computed in the approval data flow. One route worked: the contract value after
  the change, summed from custom full-term value fields on the prior activated orders' products
  (rolled up to each order) by the quote's account, plus the change, matched the expected running value
  and put an amendment in the level the source's matrix assigns on a real submission, on amendments
  before any renewal [Measured: 2026-11-12, 264, scratch, one org]. A renewal priced per lot carried no
  full-term value, so its order added 0 and a later amendment left the renewal out of the sum
  [Measured: 2026-11-12, 264, scratch, one org];
  other sources for it are open ([limitations.md](limitations.md)). Order totals alone count an until-cancelled line for one
  pricing period, so a threshold on the full commitment needs the full-term roll-up, not the
  order total [inferred, from how the order total is built].
  When it sums prior orders by account, read the account the action wrote. With quotes
  without an opportunity allowed (this repo's scratch org definitions enable it), amendment
  and renewal quotes had `AccountId` null and `QuoteAccountId` set, and an `AccountId`
  filter returned a prior value of 0 on an amendment [Measured: 2026-11-12, 264, scratch];
  amend, renew and cancel write the account only to `QuoteAccountId` when that setting is on
  [Platform behaviour, traced]. With it off, they get an opportunity and `AccountId` comes
  from it [Platform behaviour, traced; not measured], so a filter that must work on both
  kinds of org reads `QuoteAccountId` and falls back to `AccountId`.
- **The shipped approval has no deal-size dimension.** Its conditions read the discount
  level and payment terms. `RLM_Quote_Approval_Data` also returns `OriginalActionType`, but
  the `QueryApprovalData` step doesn't declare it as an output and no condition reads it
  [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Approval_Data.flow-meta.xml`,
  `RLM_Quote_Smart_Approval.flow-meta.xml`]. Amendment quotes were submitted through an orchestration
  adapted from the shipped one (one chain, ladder on the approval level, Smart Approval off)
  with a source-specific data flow and the submissions were recorded; a margin computed on a
  credit-heavy change alone (negative revenue against negative cost) fell under the floor and
  raised the level [Measured: 2026-11-12, 264, scratch, one org], so decide whether the margin dimension should read the change or the contract.
- **Level fields show the change alone until the data flow runs.** A second build kept each
  level as a quote formula (§2). Its approval data flow wrote two custom quote fields: the
  contract value after the change (activated orders on the account plus the change) and the
  contract margin after it. The deal-size and margin formulas read those fields when set and
  the quote's own totals otherwise [Measured: 2026-11-17, 264, scratch, one org]:
    - before the flow ran, an amendment's level fields showed the change's level;
    - on a probe amendment whose change alone was under the deal-size threshold, the
      contract after the change was over it, and the quote read the top level once the flow ran;
    - submitted, it went to the three approvers in turn and ended Approved.

  Submission runs the flow. To read an amendment's level without submitting, run
  `RLM_Quote_Approval_Data` on its own first ([actions-and-objects.md](actions-and-objects.md)).
  The sum reads every activated order on the account, so the probe used an account that held
  only its own contract; orders left on an account by earlier test runs would be counted
  [inferred, from the sum's filter]. That build also gave a change worth 0 or less no discount
  or margin level: a decision, recorded for the credit-heavy case above.

## 2. Compute each level as a Number

Conditions test the outputs of background steps and other steps, or flow formulas; the docs
never show a condition reading quote-line fields directly
[Help: `ind.approvals_example_configure_an_approval_workflow`]. Smart Approvals compares the single
value each condition resolved to, in a supported datatype
(Number and Text are the documented-safe types)
([limitations.md](limitations.md) → Smart Approvals). So reduce line data to quote-level numbers before
the approval stage. Choose
where each level is computed:

| Where | Use for | Repo precedent |
|---|---|---|
| Pricing procedure → line field → roll-up on the quote | Line-based levels (discount per line, a non-catalog line) | `approval_flags.json` writes `RLM_Approval_Level_Calc__c`; `Quote.RLM_Approval_Level__c` is MAX of it |
| Approval data flow (background step) | Quote-level values (margin, net value, quote validity, payment terms), and the MAX across dimensions | `RLM_Quote_Approval_Data` returns `DiscountApprovalLevel`, `PaymentTerms` |
| Roll-up summary field | A MAX, MIN or count over lines | `Quote.RLM_Approval_Level__c` (MAX of `QuoteLineItem.RLM_Approval_Level_Calc__c`) |
| A loop over the lines in the approval data flow | Line conditions on the line's product (family, a custom product flag), which a roll-up summary's filter can't reach | None shipped; measured below |
| Quote formula fields over line roll-ups, read by the data flow | A level that must show without a submission (an internal what-if quote) | None shipped; measured below |

- **Line conditions in a loop:** get the quote's lines (Get Records on `QuoteLineItem` by
  `QuoteId`, all records), loop over them, and count or take the maximum in assignments;
  turn the results into levels after the loop. In a measured run [Measured: 2026-11-12, 264]:
    - a flow formula read `Product2.Family` and a custom `Product2` field through the loop
      variable (`{!<loop>.Product2.Family}`) over the Get Records collection;
    - Percent fields come in percent units: a line `Discount` of 24% reads as 24, so test
      `> 15`, not `> 0.15`;
    - a line-floor count (line `Margin` below a floor) and a below-cost count
      (`NetUnitPrice < UnitCost`) each raised the level on the lines they should, and not on
      the others.

  The loop reads the lines' stored values, so reprice first all the same.
- **"Any line below X":** express it as a count of lines that break the rule, then test
  "count > 0". Smart Approvals rejects the NOT operator, so don't write it as "NOT all lines
  pass" [Help: `ind.approvals_smart_approval_limitations`].
- **Freshness:** a level stored on lines comes from the last reprice, with no staleness
  guard. Make reprice part of submission [Repo: `datasets/expression_set_overlays/README.md`].
  The approval status has none either: a quote approved and then repriced to a higher level
  keeps Approved, because nothing resets the status [inferred: no shipped or measured build
  resets it; not run]. A Quote validation rule refusing `Quote.Status` Presented or Accepted while
  `RLM_Approval_Level__c` is above 0 and `RLM_Approval_Status__c` isn't Approved refused an unapproved quote
  [Measured: 2026-11-17, 264, scratch, one org], but it reads the current status, so it
  doesn't catch this case. [Open: build and run a guard that records the approved level and
  refuses presenting, or resets the status, when the level rises above it]
- **Security:** keep stored levels read-only for submitters
  [Repo: `docs/references/revenue-cloud-permissions.md`].

**What the shipped discount level measures.** "The procedure" below is
`force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml`.
- The approval-flags overlay bands only `ItemDiscountPercentage`
  [Repo: `datasets/expression_set_overlays/approval_flags.json`], the line's own manual
  discount percent (the `Discount` attribute of `SalesTransactionItem`)
  [Repo: `docs/references/context-definitions/RLM_SalesTransactionContext.contextDefinition-meta.xml`].
- The procedure applies that percentage in `Applyamountbasedandpercentagebaseddiscounts`,
  after the bundle and volume steps, the contract discount and the line's amount discount.
  So its base is the net unit price those left, not list [Repo: the procedure; `pricing-procedures` →
  [elements/manual-discount.md](../../pricing-procedures/references/elements/manual-discount.md)].
- The overlay runs after `Calculatecostandmarginforpricedlines` and before the header
  discount steps and `DiscountDistributionService` [Repo: overlay placement, procedure step
  order]. So bundle, volume and contract pricing, a line amount discount, and a header
  discount spread to lines don't raise the level.
- A source that measures discount off list needs its own percentage, for example a formula
  step at the same point that computes it from `ListPrice` and `NetUnitPrice`, banded the
  same way.

**Discount against a standard net, computed in pricing.** A source that measures discount on
top of a standard price (after volume, contract or program pricing) can have the procedure
keep that base. A second build did, instead of computing the level in the data flow's line loop
[Measured: 2026-11-17, 264, scratch, one org]:
- A step after the steps that build the standard price, and before target-margin pricing and
  the manual discount, copies `NetUnitPrice` into a custom line field: the standard net.
- A step before the shipped approval-flag steps writes a second line field,
  `ROUND((standard net − NetUnitPrice) / standard net × 100, 4)`, 0 when either is missing.
- The shipped band steps were edited to band that field instead of `ItemDiscountPercentage`,
  so `Quote.RLM_Approval_Level__c` and the line's `RLM_Approval__c` carry the source's
  discount level.
- Both fields are mapped into the pricing context like the shipped approval fields
  [Repo: `datasets/context_plans/Approvals`].
- Target-margin pricing counts as discount: a line priced to a target margin, with no manual
  discount, took a level from its distance below the standard net. `ItemDiscountPercentage`
  doesn't see that pricing.
- A line exactly on a band's threshold stayed under it, and one 0.01 point over took the level.

**Levels as quote fields.** That build made every other dimension a quote formula over line
roll-ups, plus one formula for their MAX; `RLM_Quote_Approval_Data` reads the fields and returns
them. So a quote shows its level whether or not it is submitted:
- an internal what-if round that is never submitted
  ([quote-negotiation-rounds](../../quote-negotiation-rounds/SKILL.md)) read its level from the quote;
- in every case, the quote's fields and the data flow run on its own gave the same levels
  [Measured: 2026-11-17, 264, scratch, one org].

The costs: a formula can't read every line field (below), and values only the data flow
computes reach the level after it runs (§1, amendments).

**Billing frequency and commitment term.**
- `QuoteLineItem` formula fields can't read `SellingModelType`, `PricingTermUnit` or
  `SubscriptionTermUnit`. The deploy refused each as a field that does not exist, though
  describe lists them, and a roll-up over such a formula was refused as not deterministic
  [Measured: 2026-11-17, 264, scratch, one org].
- **Billing:** flag the line in the pricing procedure instead. Two groups filtered on
  `SellingModelType` and `ItemBillingFrequency` set a mapped line field to 1 when the frequency
  isn't the standard one for its selling model (for example a term-defined line not billed
  annually); a blank frequency counted as standard. A quote roll-up counts the flagged lines,
  and a count above 0 is the level. A line switched to a non-standard frequency took the level
  and went to the first approver [Measured: 2026-11-17, 264, scratch, one org].
- To test it, set a billing treatment on the line with the new frequency. 264 refused a
  `BillingFrequency` change on a line with no treatment, and lines that ride on the org's default
  treatment carry none [Measured: 2026-11-17, 264, scratch, one org]
  ([billing-setup](../../billing-setup/SKILL.md), Quick Rule 3).
- **Commitment term:** a line formula can read `StartDate`, `EndDate` and `SubscriptionTerm`.
  That build flagged a line with a subscription term when
  `EndDate < ADDMONTHS(StartDate, <standard months>) - 1`, counted the flags in a roll-up, and
  took the level when the count was above 0 [Measured: 2026-11-17, 264, scratch, one org].
- Set a short term by the end date. `SubscriptionTermUnit` Months on annual term-defined bundle
  lines wasn't taken: the lines kept Annual, through Place with configuration skipped and
  pricing forced. An earlier end date set the term, and the lines priced for a fraction of a
  year [Measured: 2026-11-17, 264, scratch, one org].
- A shorter term also shrinks full-term value, so the measured short-term case took a margin
  level as well.
- **On amendments:** a change late in the term co-terms to the contract end, so its lines can
  run under the standard term. That build returned commitment level 0 on any quote carrying
  the commitment-start date its lifecycle flow stamps on amendment and renewal quotes, so
  co-termed amendments weren't flagged. It's a design decision: record it, with its cost (an
  amendment that does shorten the commitment isn't flagged either) [inferred].

**Line guards (below floor margin, below cost).**
- The shipped procedure computes line margin (`ItemMargin__std`, net total less unit cost
  times quantity, over net total) only for lines with a unit cost, before the header discount
  steps [Repo: the procedure, `Filterlineswithunitcost` and `Calculatetotalcostandmargin`].
  A guard placed where the flags sit can read it; decide what a line with no cost means. A
  guard can also be counted in the data flow's line loop (above).
- A guard sees only the line's resulting values. A round's bulk discount (the same discount
  set on every line) and a rep's override on one line end up in the same fields, and nothing
  in the shipped model records which set them. If the source treats them differently,
  give the guard a marker it can read: a line field the bulk step sets, mapped into the
  pricing context like the shipped approval fields
  [Repo: `datasets/context_plans/Approvals`], and tested in the guard's filter. This is a
  modeling recommendation, not platform behavior.
- A marker worked: a mapped custom line
  field written with the line discount by whatever applies the round (an API applier, here). Both
  survived a deep clone, and the guard counted lines below the margin floor that either had a discount different from the
  marker or carried a target margin: individually priced lines were flagged, round-discounted
  lines were not. A custom header field reset on a clone, so don't hold the marker there
  [Measured: 2026-11-12, 264, scratch, one org].
- Nothing documented sets such a marker. Bulk edit applies one value to the same field on
  every selected line, and the STLE does the same on groups
  [Help: `ind.qocal_view_and_edit_quotes`, `ind.qocal_customize_transaction_line_editor`];
  neither article says the result is recorded as a bulk edit. The repo's custom
  `QuoteLineItem` fields include no such marker
  [Repo: `force-app/**/objects/QuoteLineItem/fields/`, `unpackaged/**/objects/QuoteLineItem/fields/`,
  including `unpackaged/pre/6_fields`].
  Whatever applies the round's discount (a second bulk edit on the marker's column, or an
  API call or flow that writes the discount) would have to set the marker too, and
  something would have to clear it when a rep later overrides a marked line. None of this
  is measured beyond the API-applier case above ([limitations.md](limitations.md)).
- A round-wide header discount stays out of the level: `DiscountDistributionService` spreads
  it to lines after the level is set (above). A discount on a group row was measured through the Place API:
  a group created with Discount 10 in the same request as its lines copied 10 into each line's own `Discount` [Measured: 2026-11-29, 264, fresh scratch],
  so it should count toward the level [inferred]. No approval level was read. A later PATCH of the group changed no line
  [Measured: 2026-11-29, 264, fresh scratch] (see `transaction-line-editor/references/ui-checks.md`, item 6).
  An STLE edit of an existing group's Discount copied it into every line of the group, bundle root and children included, under the conditions stated in `transaction-line-editor/references/ui-checks.md` item 6 [Measured: 2026-11-29, 264, fresh scratch]. [Open: edit a group's Discount in the STLE on a quote with the approval-flags overlay deployed, reprice, and read the approval level the procedure sets.] Don't count on a group discount to keep a
  round's discount out of the level ([limitations.md](limitations.md)).
- A pass-through line resold at or near cost trips a below-cost guard only
  when its net price falls under cost: just under cost raised the level, at cost it did not
  [Measured: 2026-11-12, 264, scratch, one org; one pass-through line]. A floor-margin guard built to
  test only lines priced away from their round did not flag that line at list with no discount in
  bundle round quotes, even where its margin was under the floor [Measured: 2026-11-12, 264, scratch,
  one org]; that follows from the guard's design, not the platform. Two
  ways to handle it, both design choices. Keep it out of round discounts, so it never goes
  under cost. Or exempt it from the guards by a marker the filter tests, such as a product
  attribute or line field, not by product name. A marker exclusion narrows a source rule
  worded "no line may ...": record it as a decision, with the outcome of the literal reading
  beside it. The source must also say whether excluded lines still count in a blended
  margin.
- **Crossing a floor** (margin at the standard net at or above the floor, quoted margin under
  it) can be a line formula over the standard net above, `UnitCost` and `NetUnitPrice`, counted
  by a roll-up. A line discounted from a standard margin above the floor to one under it took
  the guard's level as well as the discount level [Measured: 2026-11-17, 264, scratch, one org].
  A line already under the floor at standard is never flagged. On the measured rounds the
  literal reading ("no line under the floor") would have raised every round, because several
  lines sat under the floor at list [Measured: 2026-11-17, 264, scratch, one org; computed from
  the rounds' lines, not submitted]. Record both outcomes, as above.
- A second build's below-cost guard behaved the same: just under cost took the top level and
  went to all three approvers in turn; at cost it was Approved at once
  [Measured: 2026-11-17, 264, scratch, one org].

## 3. Lay out chains and steps

- **Cumulative levels:** one chain (for example `Discount`) with one step per level. Step N
  has the entry condition `Level >= N AND step N−1 outcome = Approve`; step 1 has
  `Level > 0`. The shipped flow does this for Manager, Director and VP
  [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Smart_Approval.flow-meta.xml`].
- **Several dimensions, one approver ladder:** take the MAX of the dimension levels into one
  `ApprovalLevel` and drive the single chain from it. The approvers are the same people, so
  one chain avoids duplicate work items. With a modified copy of the shipped flows that folds
  every dimension, payment terms included, into `ApprovalLevel`, no level → Approved with no
  work items; level 1 → the first approver; a non-standard payment term mapped to a middle
  level → the approvers up to that level, in turn; level 3 → all three in turn. Each submission and its quote
  ended Approved [Measured: 2026-11-12, 264]. A second build folded eight dimensions
  (discount, margin, deal size, billing frequency, commitment term, payment terms, floor and
  cost guards) into one quote formula, returned by the data flow as `ApprovalLevel` beside one
  output per dimension; each case's chain matched its level [Measured: 2026-11-17, 264,
  scratch, one org].
- **Several dimensions, separate sign-offs:** give each its own `ApprovalChainName` when a
  dimension needs its own sign-off, usually from different approvers. Chains in one stage
  run in parallel [Help: `ind.approvals_types_of_approvals`]. The shipped `Finance` chain is
  a separate sign-off, but it routes to the same `Manager` group as the first Discount step,
  so a quote that triggers both gives that group two items.
- **Payment terms: in the ladder or in a Finance chain.** The shipped flow keeps terms out of
  the ladder: one `Payment_Terms` step in the `Finance` chain, entry
  `PaymentTerms != "Net 30"`, with its own alert and email template
  [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Smart_Approval.flow-meta.xml`,
  `datasets/sfdmu/qb/en-US/qb-approvals/README.md`]. A source that puts custom terms at a
  ladder level maps terms to a level number in the approval data flow and
  folds it into `ApprovalLevel`. The trade-off:
    - One ladder: terms pass every level up to theirs, in order, with one item per approver.
      Alerts link a template to a step [Help: `ind.approvals_email_templates`], so the
      approver isn't told whether discount or terms raised the level unless the template
      shows both.
    - A Finance chain: runs in parallel and can go to its own approver and template. The
      shipped `rejectedQuote` formula includes `Payment_Terms`, so a terms rejection also
      routes the flow to Rejected (not yet run; see Rejection below).
    - Either way, `Requires_Approval` and the stage exit conditions must cover terms.
    - A measured fold into the ladder: terms other than standard mapped to a middle level in
      a quote formula, and the `Payment_Terms` step removed from the stage, the
      `Requires_Approval` decision, the stage exit logic and the `rejectedQuote` formula. Its
      alert definition stayed in the org, unused. A non-standard term went to the approvers up
      to that level in turn and ended Approved [Measured: 2026-11-17, 264, scratch, one org].
    - Decide what blank terms mean. The shipped entry `PaymentTerms != "Net 30"` treats blank
      as non-standard; that build counted blank as the standard term.
- **Level 0:** route around the approval stage with a Decision, as the repo does
  (`Requires_Approval`). The Decision must test **every** dimension: a dimension it leaves
  out never gets approval when it is the only one triggered. The steps use explicit entry
  conditions, not "when the stage starts", so the Decision doesn't cost Smart Approvals
  eligibility.
- **Exit:** for each step, "completed OR not triggered", plus the rejection shortcut
  [Repo: `docs/features/composable-quote-approvals.md` → Exit Condition Pattern].
- **Rejection:** route any rejected step to a "Rejected" stage. In the shipped flow,
  rejecting the Discount item withdrew the open Finance item and rejected the submission
  [Measured: 2026-11-10, 264]; the reverse direction hasn't been run.
- **Recall and cancel:** a status the approval flow set (Pending) stays unless something
  resets it. The docs give a recall path in the approval flow for recall, and a
  record-triggered flow on `ApprovalSubmission` for cancel
  [Help: `ind.sf_contracts_aa_configure`]. The shipped flow has no recall path; the repo
  uses one record-triggered flow for both, `RLM_AA_Reset_Quote_Status`, which leaves the
  orchestration unchanged
  [Repo: `docs/features/composable-quote-approvals.md` → Quote approval status].
- **Resubmission: restart or Smart Approvals.** Smart Approvals is set per approval step
  (Use Smart Approval) [Help: `ind.approvals_turn_on_smart_approvals`]. On a resubmission
  after a rejection or recall, it re-evaluates each step's entry conditions against the
  previous submission and skips manual review where they are still met
  [Help: `ind.approvals_smart_or_rule_based_approvals`]; eligibility rules are in
  [limitations.md](limitations.md). All four shipped steps pass
  `ActionInput__CanUseSmartApproval = true` [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Smart_Approval.flow-meta.xml`].
    - With a level condition (`Level > N`), a step is skipped only when the new level is equal
      to or lower than the approved one; a higher level that still meets the `>` condition
      goes to review [Measured: 2026-11-12, 264, scratch; Number conditions, `>` and `<` only].
      `>=` follows the same traced bounds ([limitations.md](limitations.md)) but was not
      measured. Roll-up summary and percent-formula conditions with `>` followed the same
      rule [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org]. That
      narrows the Help's "conditions still met" (direction rule: [limitations.md](limitations.md)
      → Smart Approvals). The Help example skips two approvers whose ranges were still met and
      routes only to the third [Help: `ind.approvals_smart_approvals`; narrowed by the
      measurement above]. A
      re-review that depends on how much a value changed is Rule-Based Auto-Approvals
      [Help: `ind.approvals_smart_or_rule_based_approvals`].
    - A source that says "a resubmission restarts the chain" wants every approver to review
      again: turn Smart Approval off on that chain's steps. Left on, it can skip approvers on a
      rejected or recalled resubmission (only where the direction rule holds). What a resubmission does
      with the step's Use Smart Approval off or on, and the direction rule for which resubmissions
      auto-approve, are in [limitations.md](limitations.md) → Smart Approvals.
    - After a full approval, any later submission is a new request, so the chain restarts
      whatever the setting [Help: `ind.approvals_smart_or_rule_based_approvals`]. Rule-Based
      Auto-Approval shares that basis, so flag true after a full approval still goes to review
      [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]
      ([rule-based-auto-approvals.md](rule-based-auto-approvals.md)).

## 4. Approvers

- Assign by group or queue name rather than by ID. The shipped flow assigns to groups
  `Manager`, `Director` and `VP`, which ship in `force-app/main/default/groups/`. A new
  approver tier needs its own group there.
- In a fresh scratch org those groups have no members. An org admin who wasn't a member
  could still review those items with `reviewApprovalWorkItem` [Measured: 2026-11-10, 264].
  The dev guide requires the reviewer to be the assignee, a group or queue member, a delegate
  or above in the role hierarchy [Dev guide: `actions-obj-review-approval-work-item`], and
  the Help gives an approval administrator the right to "review or override any work item"
  [Help: `ind.approvals_personas`]. The admin held Approval Admin (through its profile and the
  `RLM_CLM` permission set group) [Measured: 2026-11-10, 264], which fits the Help. Don't rely on it for ordinary reviewers: give the groups members.
- A group member needs more than membership to review from the work item page: Run Flows, and Read on
  both approval objects. They don't need record access to the quote. A `Manager` member with those
  permissions and no record access to the quote opened the work item page and approved from its Review
  button; sharing the quote changed only whether the quote page opens [Measured: 2026-12-24, 264, scratch, default Enterprise harness build].
  That was one user, one approval definition and one org, and the user held object Read on Quote through
  the profile. The work item shows the quote's name even to a user who can't open the quote, and after
  Confirm its page still said Assigned until reloaded [Measured: same].
  [Open: without record access to the quote, a queue, Reject, a step with unanimous approval, and the
  Approvals app, the Work Guide on the quote, email and Slack; a user without object Read on Quote; an org
  whose work item sharing default was changed.]

  An earlier run made two grants together, so it can't tell which one was needed. A Standard User in the `Manager`
  group could open neither the quote ("We couldn't find the record") nor its work item ("This
  page isn't available in Lightning Experience"). After the two grants below, that user and a
  `Director` member each approved their item from the work item's Review button,
  `ReviewedById` named each of them, and the submission and quote ended Approved
  [Measured: 2026-11-18, 264, scratch, one org]:
    - **The reviewer persona,** in a permission set: Run Flows, and Read on Approval Submission
      and Approval Work Item. The personas table names only Approval Submission
      [Help: `ind.approvals_personas`]; both were granted together, so whether Approval Work
      Item is also needed was settled later: it is needed for the work item page, not for the
      `reviewApprovalWorkItem` action (see the Reviewer actions paragraph below).
    - **Read on the quote,** to look at the quote, not to approve. Keep it when reviewers should see
      what they approve. Quote access is controlled by its parent opportunity, so share
      the opportunities with the approver groups. In the measured org Opportunity sharing was
      Private and an admin with no role owned every record. An owner-based sharing rule from
      All Internal Users then shared nothing, because that group is built from roles. A
      criteria-based rule (Opportunity Name not equal to blank, Read to the approver group)
      shares every opportunity whoever owns it. Recalculation is asynchronous: before testing,
      check `UserRecordAccess` for the reviewer, or `OpportunityShare` rows with
      `RowCause = 'Rule'`.

  The repo ships neither grant ([SKILL.md](../SKILL.md) → What the repo ships). To review as a
  test user who has no password, use Login As from an admin session (Setup → Users → Login).
  Reviewer actions need no Approval Admin. A group member holding Run Flows, Read on Approval
  Submission and Read on Approval Work Item rejected from the Review button (item, submission
  and quote all Rejected), and ran the standard `reviewApprovalWorkItem` action in their own
  session. A member holding only Run Flows and Read on Approval Submission, the Help personas
  grant, could run `reviewApprovalWorkItem` (the Director item was approved, `ReviewedById` set),
  but the work item page said "This page isn't available in Salesforce Lightning Experience or
  mobile app." So Read on Approval Work Item is needed for the page, not for the action
  [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
- Approver types are User, Group, Queue and Resource, with no manager or role-hierarchy approver
  ([approval-operations.md](approval-operations.md) → Approver and step settings). Preview doesn't support Resource
  [Help: `ind.approvals_preview_feature_limitations`].
- A manager-of-the-submitter approver therefore needs a background step that resolves the
  manager's **username** into a Text output, used as a Resource assignee. Read the submitter from
  the record's InProgress Approval Submission (`SubmittedById`), then that user's `ManagerId`, then
  the manager's `Username`; the work item went to the manager as a User assignee. The same route
  with the opportunity owner's manager works too. Run on its own before a submission, the step
  returns no submitter, so test it through a real submission [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org].

## 5. Worked example (fictional)

The policy: discount levels as in §1, margin below 50% needs a Director, net value over
$2M needs a Director, and net value over $8M needs the VP. One approver ladder.

Prerequisite: margin and net value are dimensions beyond Discount and Finance, and the
design doc requires threshold policy to be externalized before adding one
[Repo: `docs/features/composable-quote-approvals.md`]. Do that first, or agree and record the
exception. The steps below keep thresholds hard-coded (edited to the §1 bands) and don't show it.

1. The pricing procedure keeps writing the line discount level (the shipped overlay,
   thresholds edited in its `addSteps`; for an org that already has it, see the design
   doc's Verification Checklist [Repo: `docs/features/composable-quote-approvals.md`]).
2. `RLM_Quote_Approval_Data` reads the quote and returns:
    - `DiscountApprovalLevel`, from the roll-up;
    - `MarginApprovalLevel`, from the quote's margin;
    - `ValueApprovalLevel`, 2 when net value is over 2,000,000 and 3 when it is over 8,000,000;
    - `ApprovalLevel`, the maximum of the three.

   Declare each new output on the `QueryApprovalData` background step
   (`outputConfigParams`), as the shipped `DiscountApprovalLevel` and `PaymentTerms` are.
3. Switch everything that reads `DiscountApprovalLevel` to `ApprovalLevel`:
    - the three step entry conditions;
    - the `Requires_Approval` decision;
    - the stage's "not triggered" exit conditions (2, 4 and 6 in the shipped flow).

   The rejection formula and alerts are per step and don't change.
4. Test cases:
    - a 20% discount at 60% margin → Manager, Director;
    - a 5% discount at 48% margin → Manager, Director;
    - $9M at 75% margin and a 5% discount → Manager, Director, VP;
    - $3M at 75% margin and a 5% discount → Manager, Director;
    - nothing triggered → Approved at once.
