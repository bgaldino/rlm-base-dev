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
advance", "services in milestones", "Net 45") and you must turn that into Revenue Cloud
records and line values. The objects are in `revenue-cloud-data-model` → `references/domains/billing.md`. Each
`[Measured: Mn]` tag is a row in [measured-264.md](references/measured-264.md), measured on 264 between 2026-11-10 and
2026-11-18; a dated tag is a later measurement. Read the scope before generalising. After setup: invoice runs and tax in
[billing-operations](../billing-operations/SKILL.md); payments, credits and the ledger in [billing-payments](../billing-payments/SKILL.md).

## Quick Rules

1. **Billing frequency is a line field, separate from the pricing term.** The selling
   model sets how a line is priced; `BillingFrequency` sets how often it is billed. When the two
   differ, Billing prorates the line total over whole and partial billing periods
   [Help: `ind.billing_change_billing_frequency_examples`]. The field is
   `QuoteLineItem.BillingFrequency`, `OrderItem.BillingFrequency2` and `AssetStatePeriod.BillingFrequency`; `Asset` has none [Measured: M9].
2. **Set the frequency on every Term Defined and Evergreen line you place through the API.**
   Place Sales Transaction with configuration Skip refused a Term Defined line without one [Measured: M1]. With Force or
   System it derived Annual from an Annual selling model [Measured: 2026-12-18, 264, one harness build]. The
   configurator's pricing step fills it only for a Months or Annual term unit [Platform behaviour, traced]. With
   Change Billing Frequency off on the product's treatments, the data-plan README reports, a line whose frequency
   differs from the pricing term can't be created by any route [Repo: `datasets/sfdmu/qb/en-US/qb-billing/README.md`].
   [Rule 2 in full](references/billing-frequency.md#quick-rule-2-in-full).
3. **A frequency that differs from the pricing term needs a billing treatment on the line.**
   The complete rule: a treatment on the quote or order line is required only when the
   line's frequency differs from the pricing term unit of its selling model (Annual on a Months
   model); a frequency equal to the term unit, or a milestone plan, needs none for this check
   (milestone billing still needs a milestone treatment, item 4). When one is required it
   must be Active and have Change Billing Frequency (`CanChangeBillingFrequency`, false by default) selected, or the
   line is refused; the check reads the line's own treatment and does not fall back to the billing
   policy. The check is skipped when Billing is not enabled in the org [Platform behaviour,
   traced]. [Measured and Help support](references/billing-frequency.md#quick-rule-3-in-full).
4. **One-time lines take no frequency, or Milestone Plan (API value `MilestonePlan`).**
   Monthly on a one-time line and Milestone Plan on a Term Defined line were refused; Milestone Plan on a one-time line
   with a milestone treatment was accepted [Measured: M4–M6]. Bill services in milestones on a one-time selling model.
   A source that bills a one-time charge periodically is an owner decision; don't force a recurring frequency onto the line.
   On bundle components placed with configuration method Force and rules on, Place reported success but stored the
   frequency blank [Measured: M11]: read it back after each Place.
   To keep it, place first, then PATCH the component lines through Place with
   configuration Skip, `BillingFrequency` `MilestonePlan` and the milestone `BillingTreatmentId`
   (measured on one org and one bundle). Options for periodic billing, what the
   PATCH kept and what is not established: [rule 4 in full](references/billing-frequency.md#quick-rule-4-in-full).
5. **In advance or in arrears is the treatment item's Billing Type, not a line field.**
   Advance bills on the billing date on or before the start date; Arrears on the first one
   after it; None is for milestone billing
   [Help: `ind.billing_policies_and_treatments_create`]. The product's billing policy picks
   the treatment ([Billing treatments](#billing-policies-and-treatments)).
6. **Payment terms live on the order, not the quote.** `Order.PaymentTermId` feeds the
   billing schedules and the invoice due date. An order without one falls back to its
   billing profile, then the account's default billing profile, then the org's default
   payment term [Help: `ind.billing_payment_terms`] [Help: `ind.billing_billing_profiles_create`]. `Quote` has no standard payment-term
   field [Measured: M9].
7. **Billing starts at order activation.** One active flow creates billing schedules and
   groups when an order is activated; more than one active flow duplicates them
   [Help: `ind.billing_setup_clone_order_to_schedule_flow`]. The repo activates
   `RLM_Order_to_Billing_Schedule_Flow` [Repo: `cumulusci.yml` → `prepare_billing` step 5].

## DO NOT

- **DO NOT** activate a second order-to-billing-schedule flow beside the repo's. Duplicate
  billing schedules follow (Quick Rule 7).
- **DO NOT** put a recurring frequency (Monthly, Annual) on a one-time line, or Milestone
  Plan on a Term Defined line. Both were refused (Quick Rule 4).
- **DO NOT** assume an approved quote payment term reaches the invoice. The shipped approval reads a custom quote
  picklist, and nothing in the repo sets `Order.PaymentTermId` from the quote ([Payment terms](#payment-terms)).
- **DO NOT** plan to mark a milestone before its billing schedule starts. The mark is refused
  until then, so a future-dated order needs a marking point on or after its start
  ([Milestone billing](#milestone-billing-for-services)).
- **DO NOT** invent milestone names, percentages or dates for a source that names none.
  Record them as decisions in the plan ([Milestone billing](#milestone-billing-for-services)).
- **DO NOT** edit an active billing treatment's currency, or deactivate the default
  treatment of an active policy. Both are refused
  [Repo: `datasets/sfdmu/qb/en-US/qb-billing/README.md`] [Help: `ind.billing_policies_and_treatments_create`].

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
  data plan loads, the billing settings, and more discovery queries (products per policy).
- [order-to-billing-flow-entry-conditions.md](references/order-to-billing-flow-entry-conditions.md): read when an activated order has
  no billing schedules or before cloning the Order to Billing Schedule flow.
- [payment-terms.md](references/payment-terms.md): read before choosing payment terms, explaining an invoice due date, or
  wiring the quote approval's payment-term picklist to billing.
- [billing-frequency.md](references/billing-frequency.md): read before placing a line whose frequency differs from the
  pricing term, billing a one-time charge periodically or by milestone, or when a line is refused for its frequency.
  It has Quick Rules 2 to 4 in full, the frequency table and notice periods.
- [treatment-selection.md](references/treatment-selection.md): read when an order product or the Billing UI modal gets an
  unexpected treatment, or the modal refuses a charge.
- [verification.md](references/verification.md): org read-back in full; read after a refused placement.
- [milestone-billing.md](references/milestone-billing.md): read when a source needs milestone billing for services,
  including what to decide when it names no milestones.
- [measured-264.md](references/measured-264.md): read before placing lines headlessly or quoting a measured claim: every
  result with its scope and test, the open questions, and the December 2026 measurements (billing term limits, direct-order AppUsageAssignment, Evergreen boundary, arrangements, zero-amount behavior, licence visibility).

## Discovery

Find what an org has before you design against it, with
`sf data query --target-org <sf_alias_or_username> -q "<query>"`:

```sql
SELECT Name, Status, BillingTreatmentSelection, DefaultBillingTreatment.Name FROM BillingPolicy
SELECT Name, Status, BillingPolicy.Name, LegalEntity.Name, IsMilestoneBilling, CanChangeBillingFrequency, ExcludeFromBilling FROM BillingTreatment
SELECT BillingTreatment.Name, Name, BillingType, MilestoneType, Percentage, ProcessingOrder, Status FROM BillingTreatmentItem ORDER BY BillingTreatment.Name, ProcessingOrder
SELECT Name, Status, IsDefault, (SELECT Type, Period, PeriodUnit FROM PaymentTermItems) FROM PaymentTerm
SELECT ApiName, IsActive FROM FlowDefinitionView WHERE Label LIKE '%Billing Schedule%'
```

## Billing frequency

A line's frequency is one of Weekly, Monthly, Quarterly, Semi-Annual, Annual or Milestone
Plan; the API values match the labels except `MilestonePlan` [Measured: M9]. On a new sale it is chosen on the quote line or the order product
[Help: `ind.billing_change_billing_pricing_frequencies`]. A Term Defined line placed without
`PeriodBoundary` was refused [Measured: M1]. The frequencies the API accepted per selling model, the save check,
combining periods (`BillingTerm`), period alignment, rounding, and what can change the frequency later are in [billing-frequency.md](references/billing-frequency.md#billing-frequency).

## Billing policies and treatments

A **billing policy** is assigned to products (`Product2.BillingPolicyId`) and groups
**billing treatments**, whose **treatment items** hold the Billing Type (Quick Rule 5).

An order product with no treatment yet gets its policy's default (selection Default or Manual), or the one whose
legal entity matches the order product's or the org default legal entity (selection Legal Entity; otherwise the policy's default). With no policy it gets the org's default
billing treatment; with none, the billing calculation fails [Help: `ind.billing_treatment_resolution`].

Only active policies and treatments count. Activate bottom-up: treatment item, then
treatment, then policy [Help: `ind.billing_policies_and_treatments_create`]. A load that
rewrites `Status` to Draft fails on a rerun once the records are Active (M12): upsert them Draft
with `skipExistingRecords`, then activate only records not yet Active.

Read [treatment-selection.md](references/treatment-selection.md) for several items on one treatment, for Exclude From
Billing (skipping some order items without holding up the rest), and for how the Billing UI's Create Billing Schedule
Group modal picks a treatment or refuses a charge.

## Milestone billing for services

Read [milestone-billing.md](references/milestone-billing.md#milestone-billing-for-services) for how milestones are set
up, planned and marked, and what to decide when a source names none.

## Payment terms

A payment term sets each invoice's due date. Rules, fallbacks and the two gaps between the shipped quote approval and
billing: [payment-terms.md](references/payment-terms.md).

## Amendments, cancellations and invoices

Quote and order values on a change are not the invoice. Where they land: `asset-lifecycle-changes`. Invoices and credit
memos after a backdated change, and frequency changes on active assets: `rlm-business-apis` →
`backdated-asset-lifecycle.md`. Milestone-billed assets, and services an amendment adds:
[milestone-billing.md](references/milestone-billing.md#milestone-billing-for-services).

**Notice periods on until-cancelled lines.** The 264 Help snapshot names no notice-period
setting for billing or cancellation. A source that requires notice before an until-cancelled line stops needs a
decision, not a setting: [options](references/billing-frequency.md#notice-periods-on-until-cancelled-lines).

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
  uses.
- For each billing promise, an activated test order has billing schedules with the expected
  frequency, treatment and payment term, and the first invoice has the expected period,
  amount and due date.
- `python scripts/ai/analyze_agent_tooling.py check` passes after edits to this skill.

### Org read-back

What these checks miss, a refused placement's leftover header, and how many schedules to expect:
[verification.md](references/verification.md).

- **Billing build or a policy, treatment or payment-term change** (`prepare_billing`, `insert_billing_data`,
  `activate_*`, `deploy_billing_id_settings`). Wait for: none (synchronous), but the plan loads records Draft, so read after the
  activation steps. Run the Discovery queries above. Compare
  with `datasets/sfdmu/qb/en-US/qb-billing/` (`BillingPolicy.csv`, `BillingTreatment.csv`, `BillingTreatmentItem.csv`,
  `PaymentTerm.csv`): one org row per CSV `Name`, none missing, none twice, `Status`
  `Active` where the CSV says Draft, exactly one `PaymentTerm` with `IsDefault` true (the CSV holds false), and exactly one active order-to-billing-schedule flow. The default treatment, legal
  entity and settings from `deploy_billing_id_settings` and `Billing.settings-meta.xml` are not queryable
  here: label them "unverified: human must read back", or retrieve `Settings:Billing` into a scratch directory and compare
  each element with the file.
- **A test quote, order and activation** ([measured-264.md](references/measured-264.md) → Test). Poll `SELECT CalculationStatus FROM Quote WHERE Id = '<quote>'`
  until the expected value (`CompletedWithPricing` on the default build, where tax is off; `CompletedWithTax` when estimated tax runs);
  any value containing `Failed`, `QuoteRequestPartiallySaved` or
  `PartialSaveSuccess` is a stop, and give up after about 5 minutes. Then read
  `SELECT Id, Product2Id, BillingFrequency, BillingTreatmentId, BillingTerm, PeriodBoundary, EndDate, TotalPrice FROM QuoteLineItem WHERE QuoteId = '<quote>'`
  and compare each line with the request body, matched by `Product2Id` (one line per line sent). After order activation, wait
  for the billing schedule flow, which runs asynchronously: poll
  `SELECT BillingScheduleNumber, ReferenceEntityItemId, BillingTerm, BillingTermUnit, BilledAmount, BillingScheduleGroup.BillingTreatmentId, BillingScheduleGroup.PaymentTermId FROM BillingSchedule WHERE ReferenceEntityId = '<order>'`
  until the order's `Status` is `Activated` and the row count equals the expected count. A count short after about
  three minutes, or none once the order's other work finishes, is a billing gate failure, not slowness. Compare the count with the order lines that bill and, matching each schedule to its line
  by `ReferenceEntityItemId`, each frequency (`BillingTermUnit`, `BillingTerm`), treatment and payment
  term with the promise. Delete the test quote and order afterwards and confirm they no longer query.
