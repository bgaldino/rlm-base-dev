---
name: billing-setup
description: >-
  Decide and set up how Revenue Cloud bills what was sold: billing frequency
  and how it relates to the selling model on quote, order and asset lines;
  billing policies, treatments and treatment items (in advance, in arrears,
  excluded); milestone billing for services, including what to decide when a
  source names no milestones; payment terms, where they live and how the
  shipped quote approval reads them; and what this repo's billing build ships.
  Use when planning or reviewing the billing side of a build, placing quote
  lines that need a billing frequency, or explaining why a line is refused for
  its billing fields. Billing schema: revenue-cloud-data-model. Invoice values
  on amendments and cancellations: asset-lifecycle-changes and rlm-business-apis.
metadata:
  area: transactions
  title: "Billing Setup"
  router: "Set up **billing**: billing frequency vs selling model, advance or arrears treatments, milestone billing for services, payment terms and the approval, what the repo's billing build ships"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Billing Setup — Frequency, Treatments, Milestones and Payment Terms

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when a commercial source says how customers are billed ("annually in
advance", "services in milestones", "Net 45") and you have to turn that into Revenue Cloud
records and line values. It covers the decisions and the line rules the platform enforces.
The objects themselves are in `revenue-cloud-data-model` → `references/domains/billing.md`. Claims are
tagged `[Help: <article>]`, `[Dev guide: <page>]`, `[Repo: <path>]`, `[Measured: Mn]` and
`[Measured: <date>, <release>, <scope>]`. Each `Mn` is a row in
[measured-264.md](references/measured-264.md), measured on 264 between 2026-11-10 and 2026-11-18; a
dated tag is a later measurement, scoped as it says. Read the scope before generalising
either. What happens after setup (invoice runs, tax, payments, credits, ledger) is in
[billing-operations](../billing-operations/SKILL.md).

## Quick Rules

1. **Billing frequency is a line field, separate from the pricing term.** The selling
   model sets how a line is priced; `BillingFrequency` sets how often it is billed. When the two
   differ, Billing prorates the line total over whole and partial billing periods
   [Help: `ind.billing_change_billing_frequency_examples`]. The field is
   `QuoteLineItem.BillingFrequency`, `OrderItem.BillingFrequency2` (also labelled Billing
   Frequency) and `AssetStatePeriod.BillingFrequency`; `Asset` has none [Measured: M9].
2. **Set the frequency on every Term Defined and Evergreen line you place through the API.**
   Place Sales Transaction with configuration Skip refused a Term Defined line without one rather than default it
   from the selling model [Measured: M1]; with Force or System configuration it derived Annual from an Annual
   selling model [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
   (`../rlm-business-apis/references/measured-api-recipes.md`). The configurator's pricing step fills
   the frequency only for a Months (Monthly) or Annual (Annual) term unit; other units get
   no automatic value, so set it explicitly [Platform behaviour, traced]. Whether Skip skips that
   step is not traced. A frequency that matches the pricing term (Monthly on a Months model, Annual on an
   Annual model) needed no billing treatment on the line, in an org where every treatment had
   Change Billing Frequency selected [Measured: M2]; item 3 gives the traced rule for when a
   treatment is required. The repo's data-plan README reports that with the flag off on the
   product's treatments a line whose frequency differs from the pricing term can't be created
   by any route [Repo: `datasets/sfdmu/qb/en-US/qb-billing/README.md`].
3. **A frequency that differs from the pricing term needs a billing treatment on the line.**
   Changing a Term Defined Annual line to Monthly was refused until the line had one
   [Measured: M3]. Help also requires that treatment to have Change Billing Frequency
   (`CanChangeBillingFrequency`) selected [Help: `ind.billing_change_billing_pricing_frequencies`]. The flag
   defaults to false [Dev guide: `sforce-api-objects-billingtreatment`].
   The complete rule: a treatment on the quote or order line is required only when the
   line's frequency differs from the pricing term unit of its selling model (Annual on a Months
   model); a frequency equal to the term unit, or a milestone plan, needs none for this check
   (milestone billing still needs a milestone treatment, item 4). When one is required it
   must be Active and have Change Billing Frequency selected, or the line is refused; the
   check reads the line's own treatment and does not fall back to the billing
   policy. The check is skipped when Billing is not enabled in the org [Platform behaviour,
   traced]. Item 2's caveat (a matching frequency needed no treatment) is the equal-frequency half
   of this rule. Other docs link here instead of restating it.
4. **One-time lines take no frequency, or Milestone Plan (API value `MilestonePlan`).**
   Monthly on a one-time line was refused, Milestone Plan with a milestone treatment was
   accepted, and Milestone Plan on a Term Defined line was refused [Measured: M4–M6]. Bill services in milestones on a one-time selling model.
   A source that bills a one-time charge periodically is an owner decision, not a field
   fix. Options: Milestone Plan with a milestone treatment (accepted on a one-time line, above) and
   one date-based milestone per instalment [Help: `ind.billing_milestone_treatment_and_item_create`],
   periodic invoicing that way unmeasured;
   or sell it on a recurring selling model with a term equal to the number of instalments
   [inferred, not measured]. Don't force a recurring frequency onto the one-time line.
   On bundle components placed with configuration method Force and configuration rules on, Place stored the
   frequency blank and kept the treatment, with success; read the frequency back [Measured: M11].
   The save check explains the refusals, not the drop: Milestone Plan is legal only on One-Time
   lines, and a treatment with a blank frequency is accepted. Why Place blanked the frequency on a
   component is not established [Platform behaviour, traced in part]. Skip kept it on a standalone line (M5). To keep it on
   components, place first, then send a second Place PATCH of the component lines with
   configuration Skip, `BillingFrequency` `MilestonePlan` and the milestone `BillingTreatmentId`:
   both were kept, no price moved, the frequency and the milestone treatment were on the order
   products after `createOrdersFromQuote` (`OrderItem.BillingFrequency2` `MilestonePlan`,
   `OrderItem.BillingTreatmentId`) and activation built one plan per line
   [Measured: 2026-11-12, 264, scratch]. One org and one bundle; the cause of the
   drop stays open. Read the frequency back after each Place.
5. **In advance or in arrears is the treatment item's Billing Type, not a line field.**
   Advance bills on the billing date on or before the start date; Arrears on the first one
   after it; None is for milestone billing
   [Help: `ind.billing_policies_and_treatments_create`]. The product's billing policy picks
   the treatment ([Billing treatments](#billing-policies-and-treatments)).
6. **Payment terms live on the order, not the quote.** `Order.PaymentTermId` feeds the
   billing schedules and the invoice due date. An order without one falls back to its
   billing profile, then the account's default billing profile, then the org's default
   payment term [Help: `ind.billing_payment_terms`] [Help: `ind.billing_billing_profiles_create`]. `Quote` has no standard payment-term
   field [Measured: M9]. The shipped approval reads a custom quote picklist that nothing
   copies to the order ([Payment terms](#payment-terms)).
7. **Billing starts at order activation.** One active flow creates billing schedules and
   groups when an order is activated; more than one active flow duplicates them
   [Help: `ind.billing_setup_clone_order_to_schedule_flow`]. The repo activates
   `RLM_Order_to_Billing_Schedule_Flow` [Repo: `cumulusci.yml` → `prepare_billing` step 5].

## DO NOT

- **DO NOT** activate a second order-to-billing-schedule flow beside the repo's. Duplicate
  billing schedules follow (Quick Rule 7).
- **DO NOT** put a recurring frequency (Monthly, Annual) on a one-time line, or Milestone
  Plan on a Term Defined line. Both were refused (Quick Rule 4).
- **DO NOT** assume an approved quote payment term reaches the invoice. Nothing in the repo
  sets `Order.PaymentTermId` from the quote ([Payment terms](#payment-terms)).
- **DO NOT** plan to mark a milestone before its billing schedule starts. The mark is refused
  until then, so a future-dated order needs a marking point on or after its start
  ([Milestone billing](#milestone-billing-for-services)).
- **DO NOT** invent milestone names, percentages or dates for a source that names none.
  Record them as decisions in the plan ([Milestone billing](#milestone-billing-for-services)).
- **DO NOT** edit an active billing treatment's currency, or deactivate the default
  treatment of an active policy. Both are refused
  [Repo: `datasets/sfdmu/qb/en-US/qb-billing/README.md`]
  [Help: `ind.billing_policies_and_treatments_create`].

## Entry Conditions

| Situation | Use |
|---|---|
| Map a source's billing rules (cadence, advance or arrears, milestones, payment terms) onto Revenue Cloud | This skill |
| Place quote lines headlessly and they are refused for `BillingFrequency` or billing treatment | This skill → [measured-264.md](references/measured-264.md) |
| What billing records, settings and flows this repo deploys | This skill → [shipped-billing.md](references/shipped-billing.md) |
| An activated order has no billing schedules, or billing must be gated per order: the flow's entry conditions | [order-to-billing-flow-entry-conditions.md](references/order-to-billing-flow-entry-conditions.md) |
| Billing object fields and relationships | `revenue-cloud-data-model` → `references/domains/billing.md` |
| Selling models and proration (how a line is priced) | `pricing-setup`; catalog design: `product-catalog-modeling` |
| Payment terms as an approval dimension, the Finance chain | `advanced-approvals` |
| Invoice and credit values after an amendment or cancellation | `asset-lifecycle-changes`; `rlm-business-apis` → `backdated-asset-lifecycle.md` |
| Changing the billing frequency of an active asset | `rlm-business-apis` → `backdated-asset-lifecycle.md` → *Changing billing frequency* |
| Loading or editing the billing data plans | `sfdmu-data-plans`, then the plan's README |
| A billing build step fails | `troubleshooting` |

## Sub-files

- [shipped-billing.md](references/shipped-billing.md): read before reusing or changing what the repo
  builds. It has the `prepare_billing` steps, the policies, treatments and payment terms the
  data plan loads, the billing settings, and the queries that show what an org actually has.
- [order-to-billing-flow-entry-conditions.md](references/order-to-billing-flow-entry-conditions.md): read when an activated order has
  no billing schedules or before cloning the Order to Billing Schedule flow.
- [payment-terms.md](references/payment-terms.md): read before choosing payment terms, explaining an invoice due date, or
  wiring the quote approval's payment-term picklist to billing.
- [milestone-billing.md](references/milestone-billing.md): read when a source needs milestone billing for services,
  including what to decide when it names no milestones.
- [measured-264.md](references/measured-264.md): read before placing lines headlessly or before
  quoting a measured claim. It has every measured result with its scope, the test that
  produced it, and the open questions, plus the December 2026 measurements (billing term limits, direct-order AppUsageAssignment, Evergreen boundary, arrangements, zero-amount behavior, licence visibility).

## Discovery

Find what an org has before you design against it (`<sf_alias_or_username>` is the SF CLI alias or username):

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT Name, Status, BillingTreatmentSelection, DefaultBillingTreatment.Name FROM BillingPolicy"
sf data query --target-org <sf_alias_or_username> -q "SELECT Name, Status, BillingPolicy.Name, LegalEntity.Name, IsMilestoneBilling, CanChangeBillingFrequency, ExcludeFromBilling FROM BillingTreatment"
sf data query --target-org <sf_alias_or_username> -q "SELECT BillingTreatment.Name, Name, BillingType, MilestoneType, Percentage, ProcessingOrder, Status FROM BillingTreatmentItem ORDER BY BillingTreatment.Name, ProcessingOrder"
sf data query --target-org <sf_alias_or_username> -q "SELECT Name, Status, IsDefault, (SELECT Type, Period, PeriodUnit FROM PaymentTermItems) FROM PaymentTerm"
sf data query --target-org <sf_alias_or_username> -q "SELECT BillingPolicy.Name, COUNT(Id) n FROM Product2 GROUP BY BillingPolicy.Name"
sf data query --target-org <sf_alias_or_username> -q "SELECT ApiName, IsActive FROM FlowDefinitionView WHERE Label LIKE '%Billing Schedule%'"
```

## Billing frequency

A line's frequency is one of Weekly, Monthly, Quarterly, Semi-Annual, Annual or Milestone
Plan; the API values match the labels except `MilestonePlan` [Measured: M9]. On a new sale it is chosen on the quote line or the order product
[Help: `ind.billing_change_billing_pricing_frequencies`].

| Selling model | Frequency the API accepted | Billing treatment on the line |
|---|---|---|
| Term Defined, Evergreen | Required under configuration Skip (the refusal names both; run on Term Defined, M1); under Force or System the API derives it on a Term Defined Annual line [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]; the pricing term's own cadence (two models run) | Not needed, with the flag on every treatment [Measured: M2] |
| Term Defined, Evergreen | A different cadence | Needed (run on Term Defined, M3), with Change Billing Frequency (Help) |
| One Time | Blank, or `MilestonePlan` with a milestone treatment on the line (not kept in M11: bundle components placed with configuration Force, rules on) | Optional with a blank frequency [Measured: M2, M5] |

`MilestonePlan` on an Evergreen line wasn't tested (the save check refuses it on Term Defined and Evergreen lines).

The save check, as read, skips a blank frequency on insert and refuses a blank only when a
saved line's frequency is changed and the result is blank; it applies only when billing is enabled. M1 refused a new Term
Defined line with a blank frequency anyway; that is measured and the source read doesn't explain it.
A save error on a line can hide the rule message. On the synchronous path, a refused line save is
what comes back, and configuration messages from that call aren't written as error logs (traced in
part; the asynchronous path wasn't traced), so read the response rather than the error log
[Platform behaviour, traced in part]. Amend, renew and cancel lines have further rules not read.

- **Combining periods:** `BillingTerm` bills several frequency units as one period, for
  example Monthly with a term of 3. It defaults to 1 [Help: `ind.billing_multiple_term_billing`]
  [Measured: M7]. That article calls the field Billing Term Unit; its API name is
  `BillingTerm` [Measured: M9].
- **Period alignment:** `PeriodBoundary`, `PeriodBoundaryDay` and `PeriodBoundaryStartMonth`
  anchor the periods (anniversary, calendar, a fixed day or start month). Not every
  combination is valid for every frequency [Help: `ind.billing_field_combination_requirements`].
  A Term Defined line placed without `PeriodBoundary` was refused [Measured: M1].
- **Rounding:** an Evergreen line priced yearly and billed monthly can bill a few cents
  less over the year ($100 a year billed as 12 × $8.33) [Help: `ind.billing_frequency_change_flow_impact`].
- **Later changes:** on an active subscription, only a zero-quantity field amendment changes
  the frequency, never a renewal or cancellation, and Weekly can't change to or from another
  frequency [Help: `ind.billing_frequency_change_flow_impact`]. The API steps are in
  `rlm-business-apis` → `backdated-asset-lifecycle.md`.

## Billing policies and treatments

A **billing policy** is assigned to products (`Product2.BillingPolicyId`) and groups
**billing treatments**. Help describes a non-milestone treatment with one **treatment
item**, which holds the Billing Type (Advance, Arrears, None) [Help:
`ind.billing_policies_and_treatments_create`]; the platform also accepts several items on
one: a Percentage item and a Remainder item activate together (in
`RLM_BillingScheduleGroupServiceTest`) [Measured: 2026-11-26, 264, scratch].

How an order product gets its treatment, when it doesn't have one
already [Help: `ind.billing_treatment_resolution`]:

| Policy's Billing Treatment Selection | Treatment assigned |
|---|---|
| Default or Manual | The policy's default treatment |
| Legal Entity | The treatment whose legal entity matches the order product's (or the org default legal entity); otherwise the policy's default |
| (product has no policy) | The org's default billing treatment; with none, the billing calculation fails |

Only active policies and treatments count. Activate bottom-up: treatment item, then
treatment, then policy [Help: `ind.billing_policies_and_treatments_create`]. A load that
rewrites `Status` to Draft fails on a rerun once the records are Active (M12). Upsert them Draft
with `skipExistingRecords`, then activate only records not yet Active; `qb-billing` and the
`activate_billing_records` Apex task show the pattern.

The Billing UI's Create Billing Schedule Group modal picks its treatment from this model
[Repo: `unpackaged/post_billing_ui/classes/RLM_BillingScheduleGroupService.cls`]; it
considers the active, non-milestone, billable treatments of the chosen legal entity in the
charge's currency, oldest first, counting only their active items typed Advance or Arrears
(a None-type item is ignored; several items of one timing are fine). A recurring charge
takes the first treatment whose items all bill in the chosen timing; one with items in both
timings is ambiguous and skipped (when it is the only match, the refusal says it has items
in both timings and must be split). A one-time charge offers no timing (one sent is
ignored), so ambiguity does not apply, but a treatment is still sent (with none sent the
platform picked a treatment of the legal entity in another currency, a JPY one for a EUR
charge [Measured: 2026-11-26, 264, scratch]): the first Advance-only treatment, else the
first Arrears-only one, else (last, since what the platform bills for it on a one-time
charge is unmeasured) the first with both timings. A legal entity with no such treatment,
including one whose treatments are all in another currency, is refused before the action
with a message naming the currency and entity (and the timing, for a recurring charge); a
charge currency that is not an active `CurrencyType` of the org, or a legal entity that is
not active and visible to the user, is refused first, before any treatment lookup. The read
filters on the charge currency and is capped at 1000 items, oldest first; a read that runs
past the cap drops the last treatment when it may be cut short, and if nothing then fits the
refusal says the lookup was cut off rather than that no treatment exists (a one-time charge
also refuses a cut-off read whose choice is not Advance-only, since an Advance-only
treatment may lie past the cap). Sharing cannot hide a treatment (its organization-wide
default is public, its items controlled by it [Measured: 2026-11-26, 264, scratch]), so
"none" means none exists.

**Exclude From Billing = Yes** on a treatment skips billing schedules and invoices for the
order items that carry it, without holding up the rest of the order. Switch it back, or give
the item a billable treatment, and reprocess the order when they are ready
[Help: `ind.billing_policies_and_treatments`].

## Milestone billing for services

<a name="milestone-billing-for-services"></a>

Moved to [`milestone-billing.md`](references/milestone-billing.md#milestone-billing-for-services): milestone billing for services, including what to decide when a source names no milestones.

## Payment terms

A payment term sets each invoice's due date, and the shipped quote approval's payment-term picklist does not reach the
order's term on its own. Rules, fallbacks and the two gaps: [payment-terms.md](references/payment-terms.md).

## Amendments, cancellations and invoices

Quote and order values on a change are not the invoice. For where change values land, read
`asset-lifecycle-changes`. For invoices and credit memos after a backdated change, and
frequency changes on active assets, read `rlm-business-apis` → `backdated-asset-lifecycle.md`.
For milestone-billed assets, and services an amendment adds, see [Milestone billing for services](references/milestone-billing.md#milestone-billing-for-services).

**Notice periods on until-cancelled lines.** The 264 Help snapshot names no notice-period
setting for billing or cancellation: its only notice terms are collections reminders and
contract-document key terms, neither of which gates a cancellation. A source that requires
notice before an until-cancelled line stops needs a decision, not a setting. Options:
a validation on cancellation quotes comparing the cancellation date with the notice
window, or a process rule outside the product. Record which, and the window's start
(request date or quote date) [inferred, not measured].

## Examples

**"Subscriptions billed annually in advance."** Give each subscription product a policy
whose treatment item is Billing Type Advance; in this repo that is *Billing Policy -
Advance*. Then:
- keep Change Billing Frequency selected on the policy's treatments (Quick Rule 2);
- on an Annual selling model, place lines with `BillingFrequency` Annual and no treatment
  on the line;
- on a Monthly selling model, place Annual with a treatment that has Change Billing
  Frequency selected.

Check the first invoice's period against the period-boundary examples
[Help: `ind.billing_field_combination_requirements`].

**"Services billed in milestones" with no milestones named.** Sell the service on a
one-time selling model and place the line with `BillingFrequency` `MilestonePlan` and the
milestone treatment in `BillingTreatmentId` [Measured: M5]. Leaving the treatment to the
product's policy wasn't placed. Put the milestone names,
types, offsets and shares in the plan as open decisions, and test the plan's milestones
after order activation.

**"Net 60 needs Finance approval."** The shipped approval already routes it. For billing,
add a `Net 60` payment term with a 60-day Period-Based item, activate it, and set the
order's `PaymentTermId` when the order is created from the quote.

## Validation Checks

- The Discovery queries show active policies, treatments with active items, the payment
  terms the source names, and one active order-to-billing-schedule flow.
- A test quote places with the frequencies the plan promises, through the route the demo
  uses ([measured-264.md](references/measured-264.md) → Test).
- For each billing promise, an activated test order has billing schedules with the expected
  frequency, treatment and payment term, and the first invoice has the expected period,
  amount and due date.
- `python scripts/ai/analyze_agent_tooling.py check` passes after edits to this skill.

### Org read-back

- **Billing build or a policy, treatment or payment-term change** (`prepare_billing`, `insert_billing_data`,
  `activate_*`, `deploy_billing_id_settings`; [shipped-billing.md](references/shipped-billing.md)). Wait for: none
  (synchronous), but the plan loads records Draft and later tasks activate them, so read after the
  activation steps. Run the Discovery queries above with `--target-org <sf_alias_or_username>`. Compare
  with `datasets/sfdmu/qb/en-US/qb-billing/` (`BillingPolicy.csv`, `BillingTreatment.csv`, `BillingTreatmentItem.csv`,
  `PaymentTerm.csv`): one org row per CSV `Name`, none missing, none twice (a rerun must not add rows; the other
  `qb-billing` CSVs, legal entities, ledger and accounting periods, and `insert_q3_billing_data` rows are not compared
  here: this check does not detect missing or extra rows in them), `Status`
  `Active` where the CSV says Draft, and exactly one `PaymentTerm` with `IsDefault` true (the CSV holds false; the
  activation script sets it). Exactly one active order-to-billing-schedule flow. The default treatment, legal
  entity and settings from `deploy_billing_id_settings` and `Billing.settings-meta.xml` are not queryable
  here (`BillingSettings` is not queryable through the Tooling API): label them "unverified: human must read back",
  or retrieve `Settings:Billing` into a scratch directory and compare each element with the file.
- **A test quote, order and activation** ([measured-264.md](references/measured-264.md) → Test). The Place response is synchronous but pricing and save settle afterwards: poll `SELECT CalculationStatus FROM Quote WHERE Id = '<quote>'`
  until the expected value (`CompletedWithPricing` on the default build, where tax is off; `CompletedWithTax` when estimated tax runs; list in `ramped-quotes` skill, `verify-and-discover.md`); any value containing `Failed`, `QuoteRequestPartiallySaved` or
  `PartialSaveSuccess` is a stop, and give up after about 5 minutes. Then read
  `sf data query -q "SELECT Id, Product2Id, BillingFrequency, BillingTreatmentId, BillingTerm, PeriodBoundary, EndDate, TotalPrice FROM QuoteLineItem WHERE QuoteId = '<quote>'" --target-org <sf_alias_or_username>`
  and compare each line with the request body, matched by `Product2Id` (one line per line sent; a refused placement can leave an empty
  quote). When the response `salesTransactionId` is empty, a header may still exist: find it with the orphan query in `../rlm-business-apis/references/measured-api-recipes.md` (`Quote` name prefix, empty `QuoteLineItems` subquery); no equivalent was measured for an Order graph, so read an order back by name prefix and label it "unverified: human must read back" if none is found. After order activation, wait for the record-triggered billing schedule flow, which runs asynchronously
  ([order-to-billing-flow-entry-conditions.md](references/order-to-billing-flow-entry-conditions.md)): poll
  `SELECT BillingScheduleNumber, ReferenceEntityItemId, BillingTerm, BillingTermUnit, BilledAmount, BillingScheduleGroup.BillingTreatmentId, BillingScheduleGroup.PaymentTermId FROM BillingSchedule WHERE ReferenceEntityId = '<order>'`
  until the order's `Status` is `Activated` and the row count equals the expected count (one schedule per billable order line is the
  measured case; where the plan differs, record the observed count as the baseline). If the count is short after about three minutes, or none appear after the order's other work finishes, treat it as a billing gate failure, not
  slowness. Compare the schedule count with the order lines that bill, and, matching each schedule to its order line
  by `ReferenceEntityItemId`, each frequency (`BillingTermUnit`, `BillingTerm`), treatment and payment
  term with the promise. Delete the test quote and order afterwards and confirm they no longer query.
