# Commitment-term discount (List Group + Formula-Based Pricing)

> Pattern file under `elements/`, like
> [`price-revision-compound-uplift.md`](price-revision-compound-uplift.md): it combines existing
> elements rather than documenting a new one. Release 264 / API v68.0. Sources: Help
> `ind.pricing_list_group_list_operation.htm`, `ind.pricing_formula_based_pricing.htm`,
> `ind.pricing_add_the_subscription_price_proration_element.htm`,
> `ind.product_catalog_product_selling_model.htm`,
> `ind.pricing_add_the_price_adjustment_matrix_element.htm`; dev guide
> `actions-obj-run-salesforce-headless-pricing.md`; shipped `RLM_DefaultPricingProcedure`; a live
> run on a 264 scratch org (QuantumBit build) on 2026-11-10; real quotes and headless runs on a
> fresh 264 ent-sb0 scratch org on 2026-11-11; a build on a 264 scratch org on 2026-11-16; a 264 (USA796) ent-sb0 harness build on 2026-11-26; and three fresh 264 ent-sb0 scratch orgs on 2026-11-29: the first for rounding, the Price Adjustment Matrix bands, the headless One Time guard, the header gate and the +2% and contract-price renewals; the second (tagged "second fresh scratch") for amendments, the criterion 9 isolation and the list-price-asset renewals; and another (tagged "third fresh scratch"; the labels are not chronological) for the saved One Time line, the IsNull/IsNotNull probe and the Override row, and the toolkit-upload No Match.
>
> Tags follow the skill's legend: Help, Dev guide and Repo name the source, and a Measured tag
> gives the date, release and org kind of a live result: a headless pricing run (request and
> response shapes in [runtime-and-observability.md](../../../pricing-debug/references/runtime-and-observability.md)), a describe,
> or a save. The 2026-11-10 run was on a scratch org. The 2026-11-11 run, on a fresh ent-sb0
> scratch org, priced real quotes (Place Sales Transaction, configuration rules on, and a group
> ramp built in the quote UI) as well as headless requests. The 2026-11-16 build was on one scratch org.
> The 2026-11-26 run was on one ent-sb0 harness build. The 2026-11-29 runs were on three fresh scratch orgs: tags reading "fresh scratch" are the first, and "second fresh scratch" the second (amendments, criterion 9 isolation, list-price-asset renewals). "Third fresh scratch" is another fresh build that day (the saved One Time line, the IsNull probe and the Override row, and the toolkit-upload No Match); the labels are not chronological. "Fresh scratch, two orgs" means the first and the "third fresh scratch" org.

A commitment-term discount gives an extra percentage off a subscription line because the customer
commits to a long term. The rule modeled here: **annual Term Defined subscriptions committed for 48
months or more get a further 6% off, applied after the line's other standard discounts; the
discounted net is rounded to the cent, then the 6% is applied, then the result is rounded again.**
Shorter terms and Evergreen lines are unchanged. One Time lines were not in the first run; a later
run priced them without error with criterion 11 in place (see [Open questions](#open-questions)).

Worked example: list 1,000, 10% and 5% discounts → net 855.00 → × 0.94 →
**803.70**. A 36-month term stays at **855.00**.

All figures here are illustrative; the full note is under [Measured result](#measured-result).

## Contents

- [When to use it](#when-to-use-it)
- [Inputs it reads](#inputs-it-reads)
- [Configuration](#configuration)
- [Placement](#placement)
- [Rounding before a negotiated discount](#rounding-before-a-negotiated-discount)
- [Overlay shape](#overlay-shape)
- [Measured result](#measured-result)
- [Line inputs on real quotes](#line-inputs-on-real-quotes)
- [Verify](#verify)
- [Troubleshooting](#troubleshooting)
- [Route (a): Price Adjustment Matrix](#route-a-price-adjustment-matrix)
- [Open questions](#open-questions)

## When to use it

- The 264 Help and dev-guide snapshots document no pricing element built for term-based or
  commitment-based discounts (Commitment Rate Adjustment is a rating element for
  commitment-based usage products [Help: ind.rm_commitment_rate_adjustment.htm]), so a term
  discount is built from general elements.
- Use this pattern (route b, a filter plus a formula) when the rule is one or a few fixed
  thresholds with a fixed percentage. It needs no decision table, recipe mapping, custom field or
  context change: every tag it reads is standard [Measured: 2026-11-10, 264, scratch].
- Use route (a), a Price Adjustment Matrix over a custom decision table, when business users must
  maintain many term bands as data. See [Route (a)](#route-a-price-adjustment-matrix) below.

## Inputs it reads

All are standard tags on the `SalesTransactionItem` node of the sales transaction context, per a describe of RLM_SalesTransactionContext [Measured: 2026-11-10, 264, scratch].

| Tag | Context attribute | What it carries |
|---|---|---|
| `SellingModelType` | `SellingModelType` | The selling model type: One Time, Term-Defined or Evergreen [Help: ind.product_catalog_product_selling_model.htm]. The shipped filters compare it with `'TermDefined'` and `'Evergreen'` [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml] |
| `PricingTermUnit` | `PricingTermUnit` | The selling model's pricing term unit; `Annual` for an annual subscription |
| `ItemSubscriptionTerm` | `SubscriptionTerm` | The line's subscription term, a number |
| `ItemSubscriptionTermUnit` | `SubscriptionTermUnit` | The unit of that term. The `QuoteLineItem` picklist offers `Months`, `Quarterly`, `Semi-Annual`, `Weekly`, `Annual` [Measured: 2026-11-10, 264, field describe] |
| `ItemPricingSource` | `PricingSource` | `LastTransaction` on lines priced from a prior transaction; the shipped filter Filterlineswithoutlasttransactionpricing excludes those lines [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml] |
| `NetUnitPrice` | `NetUnitPrice` | The running net unit price after the standard discounts |

The term is compared in its own unit, so the filter accepts either form of a 48-month commitment:
48 or more `Months`, or 4 or more `Annual`. That the filter accepts either unit was measured headless (with other threshold values). On a saved quote line,
send the term in the selling model's unit; see
[Line inputs on real quotes](#line-inputs-on-real-quotes).

## Configuration

One top-level List Group with two children [Help: ind.pricing_list_group_list_operation.htm:
the filter must be the first child, one filter per group].

**1. List Operation (filter), `AdvancedListFilter`, child 1.** Condition logic
`1 AND 2 AND 3 AND 4 AND 9 AND 10 AND ((5 AND 6) OR (7 AND 8))`:

| # | Resource | Operator | Value |
|---|---|---|---|
| 1 | `SellingModelType` | Equals | `'TermDefined'` |
| 2 | `PricingTermUnit` | Equals | `'Annual'` |
| 3 | `ItemSubscriptionTerm` | IsNotNull | |
| 4 | `ItemSubscriptionTermUnit` | IsNotNull | |
| 5 | `ItemSubscriptionTermUnit` | Equals | `'Months'` |
| 6 | `ItemSubscriptionTerm` | GreaterThanOrEquals | `48` |
| 7 | `ItemSubscriptionTermUnit` | Equals | `'Annual'` |
| 8 | `ItemSubscriptionTerm` | GreaterThanOrEquals | `4` |
| 9 | `ItemPricingSource` | NotEquals | `'LastTransaction'` |
| 10 | `NetUnitPrice` | IsNotNull | |

- The not-null criteria (3, 4, 10) follow the Help rule that a null tag compared in a filter
  returns an error [Help: ind.pricing_list_group_list_operation.htm]. Criterion 2 has no such
  guard, and `PricingTermUnit` must be null on a One Time selling model
  [Dev guide: sforce-api-objects-productsellingmodel.md]. A bundle can mix One Time, Term
  Defined and Evergreen lines, since each child keeps its own selling model options
  ([product-catalog-modeling → Selling models inside bundles](../../../product-catalog-modeling/references/selling-models-and-lifecycle.md#selling-models-inside-bundles)).
  As a precaution, add criterion 11, `PricingTermUnit` IsNotNull, ahead of the comparison it
  guards, as in Help's example (`{LineItem equals isNotNull} AND {LineItem equals 100}`):
  `1 AND 11 AND 2 AND 3 AND 4 AND 9 AND 10 AND ((5 AND 6) OR (7 AND 8))`. The filter does not stop at the first false
  criterion: it evaluates every criterion and treats one that reads an empty tag as unknown. If
  the result is the same with the unknown taken as true or as false, the filter returns that
  result; if the unknown would change the result, the pricing step fails with a missing-values
  error, and the filter returns false, failing the decision service [Platform behaviour, traced].
  That error path applies because resource-value defaulting is off for pricing. There is no org-level switch for it: defaulting is a property of the expression set itself, fixed when the set is created, and a pricing expression set cannot select it, so no setting changes this for pricing [Platform behaviour, traced]. (Where a process type allows defaulting and it is on, an empty value becomes false and never errors.) That a comparison
  on an empty tag yields unknown rather than throwing was inferred from the null branch, not read from
  the operator code. So, under those conditions, the guard works wherever it sits in the logic: a
  false `IsNotNull` makes the unknown criterion irrelevant. A compiled-expression filter path also
  exists in 264; it was traced to drop the row silently, without an error, when an empty value decides
  the outcome. Which path the shipped main filter takes is undetermined, so an unguarded empty field
  can be dropped silently or fail the step depending on the path. The overlay and the measured result
  below do not have the guard; the 2026-11-11 build did, and priced One Time lines without error
  ([Line inputs on real quotes](#line-inputs-on-real-quotes)). With criteria 1 and 11 both removed, a headless One Time line priced unchanged with no error [Measured: 2026-11-29, 264, fresh scratch, two orgs]; the pricing result returned `PricingTermUnit` as an empty string [Measured: 2026-11-29, 264, fresh scratch]. In a separate probe clone keyed on the line's SKU, a group filtering `PricingTermUnit` IsNull took the same line shape, one filtering IsNotNull did not, and no error was raised [Measured: 2026-11-29, 264, third fresh scratch]. This section traces two filter paths, the interpreted one (missing-values error) and the compiled one (silent drop); which one the main filter takes is undetermined, see the Open under [Open questions](#open-questions). An unchanged price cannot tell a silent drop from a non-match.
  A saved One Time quote line, through the same overlay rebuilt on the third org and set in Revenue Settings, also priced unchanged with no error [Measured: 2026-11-29, 264, third fresh scratch], but it carried no term, so the term criteria could have excluded it on their own [inferred]; see [Open questions](#open-questions).
- Criterion 9 copies the shipped discount filters, which skip last-transaction lines so an amended
  or renewed line does not take a discount a second time (the Filterlineswithoutlasttransactionpricing
  filter) [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml]. Without it, an amended line that carries a
  qualifying term (one created by `initiateAmendment` carried none) lost another 6% after a Force reprice
  [Measured: 2026-11-29, 264, second fresh scratch] (below). Renewals through the clone with a Flat +2% uplift (1 Annual, no contract price) priced at the sold net x 1.02 with no second 6% (with a contract price they ended at the contract price) [Measured: 2026-11-29, 264, fresh scratch].
  An amendment (+1, Quote output, not ordered) of a 4 Annual asset sold through the clone at the 6% net kept that
  net, read as created, through the clone; its line carried a Last Transaction source and no `SubscriptionTerm`. An amendment of an asset whose `PricingSource` was
  set to PriceBookListPrice by update, also with no `SubscriptionTerm`, priced at list through a copy of the clone
  without criterion 9, read as created and not Force-repriced [Measured: 2026-11-29, 264, second fresh scratch];
  creation pricing also left a 4 Annual list-price renewal at list under the clone (below), so that run does not
  isolate the term criteria. That a line with no `SubscriptionTerm` is kept out by criterion 3 (`ItemSubscriptionTerm`
  IsNotNull) is inferred from the filter [inferred] [Open: Force-reprice that amendment through the copy without
  criterion 9].
  With `SubscriptionTerm` 4 set on the amended line by a Place PATCH and a Force reprice, the clone still priced it at
  the sold net, and the same clone without criterion 9 took a second 6% after a Force reprice (28,200 to 26,508, illustrative list 30,000)
  [Measured: 2026-11-29, 264, second fresh scratch]. A renewal of a Last Transaction asset whose `RenewalTerm` was set
  to 4 Annual by update (as-is, no price revision policy, no uplift, not ordered) did the same: 28,200 with criterion
  9, 26,508 without it after a Force reprice [Measured: 2026-11-29, 264, second fresh scratch].
- **What criterion 9 means for a renewal** (for example a renewal of a 48-month asset at +2%):
  - The shipped default prices a last-transaction line on its own path. When its `NetUnitPrice`
    is null, `ListContainer` (step 8) assigns `InputUnitPrice` to it, the setup Help gives for
    pricing from the last transaction [Help: ind.qocal_set_up_price_amendments.htm]. Every
    phase 7 adjustment group (17 to 23) filters on `ItemPricingSource NotEquals
    'LastTransaction'`, and the renewal uplift group (24) runs only on lines with
    `ItemPricingSource Equals 'LastTransaction'`, action `Renew`, a policy formula and no ramp
    [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml]. See
    [price-revision-cpi.md](../../../pricing-wiring/references/price-revision-cpi.md).
    A last-transaction line with a contract price takes another path: step 13 sets its
    `InputUnitPrice` to `ItemContractPrice`, and group 26, after group 24, assigns
    `InputUnitPrice` to `NetUnitPrice` on lines with `ItemPricingSource Equals 'LastTransaction'`
    and `ItemContractPrice` not null (the steps Setinputunitpriceforlineswithcontractpricing and
    Setnetunitpriceforcontractedlasttransactionlines) [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml].
  - Help: an uplift needs the asset's Pricing Source to be Last Transaction, and under Last
    Transaction Pricing should be applied after discounts; with a list-price source the uplift is
    ignored [Help: ind.qocal_renewal_price_uplifts.htm,
    ind.qocal_consumer_price_index_and_uplifts_important_considerations.htm]. With a
    CPI/Variable uplift, Help computes the renewal net unit price from the latest asset action
    source's change in subtotal divided by its change in quantity, times (1 + the uplift)
    [Help: ind.qocal_consumer_price_index_and_price_uplifts.htm]. Whether that price includes a
    6% the earlier sale took is not documented.
  - This repo stamps `LastTransaction` on every lifecycle asset whose source is blank [Repo: force-app/main/default/flows/RLM_Update_Asset_Pricing_Source_if_Price_Revision.flow-meta.xml], and the as-is renewal recorded in
    [`../../../pricing-wiring/references/price-revision-cpi.md`](../../../pricing-wiring/references/price-revision-cpi.md) →
    Expected results took the uplift, which group 24 applies only to last-transaction lines
    [Repo: measured 2026-10-29, 264, default procedure].
  - The measured renewal lines (term 1 Annual) got no term discount from this group, and the group added nothing to them
    [Measured: 2026-11-29, 264, fresh scratch]. A Last Transaction source alone (criterion 9) keeps a line out of the group:
    a renewal with no price revision policy and no uplift, its asset's `RenewalTerm` set to 4 Annual by update, priced
    at the sold net with criterion 9 and took a second 6% without it after a Force reprice [Measured: 2026-11-29, 264, second fresh scratch]; the +2%
    Flat renewals above were not repeated at 4 Annual. The uplift (group 24) and this group
    select disjoint lines [inferred]. Without a contract price the +2% renewal took the uplift [Measured: 2026-11-29, 264, fresh scratch]
    and carried the 6% only through its starting price, which already included it. With a pricing contract
    (contract price 25,000 against a list of 30,000) both measured renewals ended at the contract price, with neither the
    2% uplift nor the carried 6%, under the term clone and under the default procedure alike [Measured: 2026-11-29, 264, fresh scratch].
    That group 26 is what writes the contract price over the uplifted net is inferred from the filters [inferred].
  - A renewal line from a list-price asset takes no uplift [Help: ind.qocal_consumer_price_index_and_uplifts_important_considerations.htm] and passes criterion 9, so after a Force reprice
    through the clone, at a 4 Annual term, it got the 6%; at creation, at the same term, it priced at list. The renewal line's
    term came from the asset's `RenewalTerm` and `RenewalTermUnit` (1 Annual on the sold assets; the renewal takes its
    term from the asset or the contract [Help: ind.qocal_renew_assets.htm]). The runs used two assets sold through the
    clone at the 6% net whose `PricingSource` was then set to PriceBookListPrice by update; only one of them also had
    its `RenewalTerm` set to 4 Annual by update. Both were renewed as-is with no price revision policy and not ordered.
    The 4 Annual one priced at list as `initiateRenewal` created it, then at list less 6% after a Force reprice through
    the clone (30,000 to 28,200); the default procedure kept it at list. The other, renewed at 1 Annual (`RenewalTerm`
    left as sold), priced at list at creation; it was not Force-repriced, so it is not a threshold contrast [Measured:
    2026-11-29, 264, second fresh scratch]. Why the
    creation pricing missed the group was not traced [Open: trace why `initiateRenewal`'s creation pricing left a
    4 Annual list-price renewal at list under the clone]. As built, one renewal line does not get both the uplift and
    the 6% [inferred].
  - Letting `Renew` lines through criterion 9 would reward a renewal's own commitment. If the
    price the renewal starts from already includes an earlier 6%, it would take the 6% a second
    time. Help's "uplifts after discounts" would put the group before group 24 rather than at
    28. Neither was built; see [Open questions](#open-questions).
- Nested parentheses in the condition logic save and evaluate as expected
  [Measured: 2026-11-10, 264, scratch].

**2. Formula-Based Pricing, `FormulaBasedPricing`, child 2.** One formula:

| Parameter | Type | Value |
|---|---|---|
| `formula-section-0-input` | `Formula` | `ROUND(ROUND(NetUnitPrice, 2) * 0.94, 2)` |
| `formula-section-0-output` | `Parameter` (output) | `NetUnitPrice` |
| `formulaSectionCount` | `Literal` | `1` |
| `selectedFunction`, `sectionCount`, `HideWaterfall`, `IsRealTime` | `Literal` | `Get`, `0`, `false`, `false` (shipped boilerplate) |

- Writing `NetUnitPrice` from a formula that reads `NetUnitPrice` is accepted; the shipped
  discount elements do the same, since the ManualDiscount steps read and write NetUnitPrice [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml]
  [Measured: 2026-11-10, 264, scratch].
- `ROUND(x, 2)` rounds half up at the second decimal: 10.005 became 10.01, then
  10.01 × 0.94 = 9.4094 became 9.41. A single rounding (10.005 × 0.94 = 9.4047) would give 9.40,
  so a measured result showing the higher cent proves both roundings ran [Measured: 2026-11-10, 264, scratch] (values shown are illustrative).
- To make the rate configurable, put `0.94` (or the percentage) in a Numeric constant
  (overlay `addVariables`) and reference it in the formula. Not measured.

## Placement

Insert the List Group as a **top-level step after the last-transaction group and before the term
pricing groups**: in the shipped default, between `Filterlineswithlasttransactionpricingandassignnettotalprice`
(27) and `Applyproratedpricingtotermdefinedlines` (28), so it becomes 28 and the rest shift down
(phases 9 and 10 of the phase table in
[procedure-anatomy-and-ordering.md](../procedure-anatomy-and-ordering.md)) [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml].

- After phase 7 (attribute, bundle, volume, manual and amount/percentage discounts), so the 6% is
  taken from the already discounted net, as the rule requires. Measured headless at this position (*Measured
  result*, below), where the discount before it was a flat input percentage; not measured against negotiated discounts
  applied after it. Use it when the source says the term discount comes last, and read the other position below before choosing.
- **Other position, for a source that applies negotiated discounts on top of programs:** after volume and before
  Manual Discount. The term discount is then taken before the negotiated one. Placed after the
  Rounding Values step (*Rounding before a negotiated discount*, below) and before Manual Discount,
  with the group switched on and off, the lines priced as the build's expected values
  [Measured: 2026-11-16, 264, scratch, one org]. Which negotiated discount types the lines carried isn't
  recorded here, so check an amount discount before relying on the order. Percentage
  negotiated discounts only change cent rounding, but an amount discount differs by more (illustrative: a
  10.00 amount off a 100.00 line with a 6% term discount nets 84.00 when the term discount comes first and 84.60
  when it comes second). Record which order the source means.
- After phase 8 (price revision): the 6% is taken from the revised price. Moving it before price
  revision only changes cent rounding, since both are multiplicative. Not measured.
- **Before** Proration and Subscription Price (phase 10). In the shipped default, Subscription Price
  (`Calculateproratedpricefortermdefinedlines`) reads `NetUnitPrice` and multiplies it by quantity
  and `PricingTermCount` into `ItemNetTotalPrice` [Repo: force-app/main/default/expressionSetDefinition/RLM_DefaultPricingProcedure.expressionSetDefinition-meta.xml]. The Help example binds ListPrice
  instead [Help: ind.pricing_add_the_subscription_price_proration_element.htm].
  So the formula only has to write `NetUnitPrice`: the line total follows (803.70 × 4 =
  3,214.80, illustrative amounts) [Measured: 2026-11-10, 264, scratch] (values shown are illustrative). In a procedure whose Subscription Price reads `ListPrice`,
  it does not.
- Far ahead of DDS and the aggregates, so the tail rule does not apply
  ([`formula-based-pricing.md`](formula-based-pricing.md) → Placement).

## Rounding before a negotiated discount

The inner `ROUND(NetUnitPrice, 2)` above rounds the net to the cent before the term discount.
Some sources also round to the cent **before the negotiated (manual) discount**, so the rep's
percentage is taken from a cent-rounded price. Neither Help nor the repo places a rounding step
there: no shipped procedure has a `RoundingValues` step, and Help's example puts it after the
formula that produces the value ([`rounding-values.md`](rounding-values.md) → Placement and
ordering, Shipped). Treat the position as the source's requirement and model it like this:

- Add a Rounding Values step that rounds `NetUnitPrice` and writes it back, after the elements
  that produce the fractional price and before the Manual Discount groups (phase 7 in
  [`../procedure-anatomy-and-ordering.md`](../procedure-anatomy-and-ordering.md): `ManualDiscount`
  22 and the amount/percentage discounts 23). Manual Discount takes the previous `NetUnitPrice`
  as its input unit price ([`manual-discount.md`](manual-discount.md) → Configuration), so it then
  discounts the rounded value.
- Help says the element rounds the output of any pricing element in a procedure
  [Help: ind.pricing_rounding_values.htm], and the platform checks no position for it except the DDS
  tail rule ([`rounding-values.md`](rounding-values.md) → Feasibility). Fields, precision and
  multicurrency behavior are in that file.
- Inside a formula, round the operand instead, as step 2 of this pattern does.
- A Rounding Values step at that position was built and ran on 2026-11-11, and manual discounts
  after it priced as expected ([`rounding-values.md`](rounding-values.md) → Rules and limits).
- Measured headless, with the step before the Manual Discount groups (one top-level Rounding Values step, `NetUnitPrice` ->
  `NetUnitPrice`, half up, no `Precision` on a multicurrency org): a fractional input of 1,000.005 was rounded to
  1,000.01 before the manual discount, and a 10% discount then gave 900.009 (900.0045 without the step). The
  result after the discount was not rounded again (900.009, and 6.7067 for 10.005 at 33%). The waterfall shows
  the step by its label with the input, the rounded output and the rule [Measured: 2026-11-29, 264, fresh scratch].
  A second Rounding Values step after the discount groups was not run; it is expected to land the discounted net on the cent [inferred].

## Overlay shape

Applied to the clone with `apply_expression_set_overlay.py --no-cascade --confirm`; captured shape
(boilerplate envelope flags omitted, same as the shipped steps) [Measured: 2026-11-10, 264, scratch] (values shown are illustrative):

```json
{
  "expressionSetApiName": "<clone>",
  "versionApiName": "<clone>_V1",
  "addSteps": [
    { "name": "RLMTermDiscountSpikeGroup", "label": "Apply Commitment Term Discount",
      "stepType": "ListGroup",
      "placement": { "afterStep": "Filterlineswithlasttransactionpricingandassignnettotalprice" } },
    { "name": "RLMTermDiscountSpikeFilter", "label": "Annual Term Lines 48 Months Or More",
      "stepType": "AdvancedListFilter", "parentStep": "RLMTermDiscountSpikeGroup", "sequenceNumber": 1,
      "advancedCondition": {
        "conditionLogic": "1 AND 2 AND 3 AND 4 AND 9 AND 10 AND ((5 AND 6) OR (7 AND 8))",
        "criteria": [
          { "sequenceNumber": 1, "sourceFieldName": "SellingModelType", "operator": "Equals", "value": "'TermDefined'", "valueType": "Literal" },
          { "sequenceNumber": 2, "sourceFieldName": "PricingTermUnit", "operator": "Equals", "value": "'Annual'", "valueType": "Literal" },
          { "sequenceNumber": 3, "sourceFieldName": "ItemSubscriptionTerm", "operator": "IsNotNull" },
          { "sequenceNumber": 4, "sourceFieldName": "ItemSubscriptionTermUnit", "operator": "IsNotNull" },
          { "sequenceNumber": 5, "sourceFieldName": "ItemSubscriptionTermUnit", "operator": "Equals", "value": "'Months'", "valueType": "Literal" },
          { "sequenceNumber": 6, "sourceFieldName": "ItemSubscriptionTerm", "operator": "GreaterThanOrEquals", "value": "48", "valueType": "Literal" },
          { "sequenceNumber": 7, "sourceFieldName": "ItemSubscriptionTermUnit", "operator": "Equals", "value": "'Annual'", "valueType": "Literal" },
          { "sequenceNumber": 8, "sourceFieldName": "ItemSubscriptionTerm", "operator": "GreaterThanOrEquals", "value": "4", "valueType": "Literal" },
          { "sequenceNumber": 9, "sourceFieldName": "ItemPricingSource", "operator": "NotEquals", "value": "'LastTransaction'", "valueType": "Literal" },
          { "sequenceNumber": 10, "sourceFieldName": "NetUnitPrice", "operator": "IsNotNull" }
        ] } },
    { "name": "RLMTermDiscountSpikeFormula", "label": "Apply 6 Percent Term Discount",
      "stepType": "BusinessKnowledgeModel", "actionType": "FormulaBasedPricing",
      "parentStep": "RLMTermDiscountSpikeGroup", "sequenceNumber": 2,
      "customElement": { "parameters": [
        { "name": "formula-section-0-input", "type": "Formula", "input": true, "output": false,
          "value": "ROUND(ROUND(NetUnitPrice, 2) * 0.94, 2)" },
        { "name": "formulaSectionCount", "type": "Literal", "input": true, "output": false, "value": "1" },
        { "name": "selectedFunction", "type": "Literal", "input": true, "output": false, "value": "Get" },
        { "name": "sectionCount", "type": "Literal", "input": true, "output": false, "value": "0" },
        { "name": "HideWaterfall", "type": "Literal", "input": true, "output": false, "value": "false" },
        { "name": "IsRealTime", "type": "Literal", "input": true, "output": false, "value": "false" },
        { "name": "formula-section-0-output", "type": "Parameter", "input": false, "output": true,
          "value": "NetUnitPrice" }
      ] } }
  ]
}
```

No `addVariables` and no `externalDependencies`: every reference is a standard tag
([`../../../expression-sets/references/authoring-and-overlays.md`](../../../expression-sets/references/authoring-and-overlays.md)
→ three scopes). `validate_expression_set.py --overlay` reports no issues.

## Measured result

A disposable clone of `RLM_DefaultPricingProcedure` with the overlay above, priced through
`runSalesforceHeadlessPricing` with the procedure named (see
[`../../../pricing-debug/references/runtime-and-observability.md`](../../../pricing-debug/references/runtime-and-observability.md) → API-based verification).
Products: a QuantumBit Term Annual product (price book list 6,500 USD, illustrative) on lines 1, 2, 4 and 5, and
an Evergreen product (illustrative list 310 USD) on line 3. Lines 1 to 4 pass
`UnitPrice` 1,000 and `Discount` 14.5, which the shipped procedure uses as the input unit price and
the percentage discount. 1,000 × (1 − 0.145) = 855.00, the same pre-term net as 10% then 5%
(1,000 × 0.90 × 0.95). Start 2026-11-10, quantity 1 [Measured: 2026-11-10, 264, scratch] (values shown are illustrative).

The threshold, term forms, rate and amounts here are illustrative; the measured run used a different threshold and rate. What was measured is the behaviour: the filter accepts either term unit, both roundings run, and Subscription Price follows `NetUnitPrice`. Table values, including the 9.41 row, are illustrative and recomputed for the neutral rate.

| Line | Selling model | Term | Clone `NetUnitPrice` | Clone `NetTotalPrice` | Default procedure `NetUnitPrice` |
|---|---|---|---|---|---|
| 1 | Term Defined, Annual | 48 Months, end 2030-11-09 | **803.70** | 3,214.80 (× 4 terms) | 855.00 |
| 2 | Term Defined, Annual | 36 Months, end 2029-11-09 | **855.00** | 2,565.00 (× 3) | 855.00 |
| 3 | Evergreen, Annual | 48 Months, no end date | **855.00** | 855.00 (× 1) | 855.00 |
| 4 | Term Defined, Annual | 4 Annual, end 2030-11-09 | **803.70** | 3,214.80 (× 4) | 855.00 |
| 5 | Term Defined, Annual | 48 Months, `UnitPrice` 10.005, no discount | **9.41** | 37.64 (× 4) | 10.005 |

Lines 1 and 2 reproduce the worked example. Line 3 shows the filter keys on the selling model
type, not the term. Before the overlay the clone returned 855.00 on lines 1 to 4, as the default
does, so the difference comes from the new group alone.

## Line inputs on real quotes

The run above passed the term inline. On real quotes (Place Sales Transaction; the last row is a
group ramp built in the quote UI) [Measured: 2026-11-11, 264, ent-sb0 scratch] (term illustrative, measured with a different term):

| Line as sent | Saved line | Result |
|---|---|---|
| Start and end dates, no term (a Term Defined Annual line, placed with System pricing and configuration method Force, configuration rules on; same result standalone and as a bundle component) | `SubscriptionTerm` null, unit `Annual` | Criterion 3 fails: the term-keyed discount step does not apply (the comparison requests also swapped the end date for term and unit) |
| `SubscriptionTerm` 48, unit `Months`, Annual selling model | Unit rewritten to `Annual`: 48 years, `PricingTermCount` 48 | Discount applied (through criteria 7 and 8, inferred from the saved unit), total over **48 terms** |
| `SubscriptionTerm` 4, unit `Annual` | As sent, `PricingTermCount` 4 | Discount applied, total over 4 terms: the correct shape |
| A segment line of a group ramp built in the quote UI | `SubscriptionTerm` 1, unit `Annual`, a ramp identifier | Criterion 8 fails: no discount unless criterion 14 below |

For a line that goes through the proration engine, the pricing term count is the number of periods in the selling model's term unit: the line's
`SubscriptionTerm` is read in that unit (48 on an Annual model is 48 annual periods, whatever unit
the line carries), and a line with no term has its count derived from its start and end dates
[Platform behaviour, traced]. An Evergreen or One Time line that reaches a Proration step and has a configured default term count takes that count directly, bypassing the engine (the shipped procedure sends no One Time line there [Repo]: [term count source](./proration-and-subscription.md#where-a-one-time-lines-term-count-comes-from)); a One Time line with no default is not prorated [Platform behaviour, traced]. A dates-only line is therefore priced over its dates, but Place does not derive `SubscriptionTerm` from dates [Platform behaviour, traced]. The trace shows Place filling a missing term context tag with the selling model's pricing term when the line's selling model option is Term Defined, but not that fill reaching the saved line. In the measured requests (price book entry only, no `ProductSellingModelId` in the request; the saved line's selling model was Term Defined) the saved unit was `Annual` but `SubscriptionTerm` stayed null: a dates-only Term Defined Annual line (System pricing, configuration method Force, rules on) was priced from its dates alone (a whole-year term count) and came out higher by exactly the missing commitment-term step, because the term-keyed discount never ran. That step is one the measured org's customised pricing procedure adds when a header switch is on (it was on; not a shipped step). The result held both standalone and as a bundle component, against a line sent with `SubscriptionTerm` and unit `Annual` instead of an end date [Measured: 2026-11-11, 264, scratch]. Why the term was not filled was not established. Send the term explicitly.

So send every Term Defined line's term in its selling model's unit (4 `Annual` for 48 months on an
annual model). The `Months` criteria (5 and 6) were seen matching only in headless runs.

No route to keying the discount on dates alone was tested. Two unbuilt options. First, a Flow or Apex
that sets `SubscriptionTerm` from the dates: a term written after pricing leaves the saved price stale
until a reprice, such as Reprice All or a Place PATCH with `pricingPref` `Force`, the two that repriced
after a header change (the header switch bullet below) [inferred]. Second, a filter on the pricing term count,
which comes from the dates, if it is readable as a filter input (it is not among the tags in Inputs it
reads) [inferred]. Proration sets that count, so the group would sit after proration rather than before
the term pricing groups (Placement), and would discount the line total while the unit price and
subscription price stay undiscounted [inferred]. [Open: build each on a dates-only Term Defined line;
control: the same line sent with `SubscriptionTerm` 4 and unit `Annual`.]

Optional criteria measured in the same build:

| # | Resource | Operator | Value | Purpose |
|---|---|---|---|---|
| 11 | `PricingTermUnit` | IsNotNull | | Guard for criterion 2 (see Configuration) |
| 12 | `<header switch tag>` | Equals | `true` | Discount only when a header checkbox is on |
| 13 | `<header switch tag>` | IsNotNull | | Guard for criterion 12 |
| 14 | `ItemRampIdentifier` | IsNotNull | | Let group-ramp segment lines through |

Logic: `1 AND 11 AND 2 AND 9 AND 10 AND 13 AND 12 AND ((3 AND 4 AND ((5 AND 6) OR (7 AND 8))) OR 14)`.

**Number the criteria 1..N with no gaps.** The table above is the full set (14). Without the
header switch (criteria 12 and 13) there are 12 criteria and the ramp criterion is number 12, not
14: logic `1 AND 11 AND 2 AND 9 AND 10 AND ((3 AND 4 AND ((5 AND 6) OR (7 AND 8))) OR 12)`.
Keeping the number 14 on a 12-criterion filter fails pricing with `Invalid criteria
reference 14. Operands list size: 12` [Measured: 2026-11-26, 264, ent-sb0 harness build].
A list group's filter criteria cannot be edited in place by the toolkit; fix a bad numbering with
`updateSteps` or a re-import ([`../../../expression-sets/references/toolkit-quick-start-and-examples.md`](../../../expression-sets/references/toolkit-quick-start-and-examples.md)).

Measured with that 12-criterion clone (formula `ROUND(ROUND(NetUnitPrice,2)*0.94,2)`, headless;
illustrative amounts, the behaviour is what was measured) [Measured: 2026-11-26, 264, ent-sb0 harness build]:

| Line | Default procedure `NetUnitPrice` | Clone `NetUnitPrice` |
|---|---|---|
| Group-ramp segment lines (3 segments) | 855.00 / 990.00 / 855.00 | 803.70 / 930.60 / 803.70 |
| 1 Annual, no ramp | 855.00 | 855.00 (no discount: criterion 3 needs a longer term) |
| 4 Annual, no ramp | 855.00 | 803.70 |

Every value matched goldens computed before the run. No context attribute or tag carries the
ramp's total term, so the group cannot discount only long ramps [Measured: 2026-11-26, 264,
ent-sb0 harness build; describe of the sales transaction context].

A line with dates but no `SubscriptionTerm` is not keyed (criterion 3 fails), see
[Line inputs on real quotes](#line-inputs-on-real-quotes).

Stacking with other percentage discounts: each step applies in turn to the previous result, with
no rounding between elements. A 10% step, then a 5% volume or manual step, then this 6% term step
take 1,000.05 to 900.045 (x0.90) to 855.04275 (x0.95) to 803.74 (x0.94) [Measured: 2026-11-26, 264, scratch org].

- With criterion 11, a One Time line alone, and One Time and Evergreen lines mixed with a matching
  line, priced unchanged with no line error (headless).
- The header switch was a `Quote` Checkbox mapped into the sales transaction context as a
  `SalesTransaction` tag of data type BOOLEAN
  ([`../../../context-service/SKILL.md`](../../../context-service/SKILL.md)); the line filter read it.
  A header-only Place PATCH of the switch with `pricingPref` `System` did not reprice the lines;
  Reprice All in the line editor did, and a header-only Place PATCH with `pricingPref` `Force` repriced
  them (measured with a text header field) [Measured: 2026-11-29, 264, fresh scratch]. Other ways of changing the header were not measured.
- Criterion 14 admits every group-ramp segment line, whatever the ramp's length [inferred from the
  filter]. The group runs after the ramp uplift, so each segment took the discount on its uplifted
  net.

A header-level total-term gate works with a header field mapped into the context. The run mapped
the Quote Number; the field type and how the comparison treated it were not recorded. The formula `IF(<field> >= 3, ROUND(ROUND(NetUnitPrice,2)*0.94,2), NetUnitPrice)`
discounted a quote whose value was 3 and not one whose value was 2 [Measured: 2026-11-26, 264
(USA796), ent-sb0 harness build, one org]. A rep without FLS on the field needs Elevated Data
Access; see [Elevated Data Access](../../../pricing-setup/references/elevated-data-access.md). The Order variant
works when the same field exists on Order and is mapped to the same tag on the Order mapping: an Order placed with
the value 3 took the discount and one with 2 did not, and a Force reprice of the saved Orders gave the same result,
so the header field is hydrated in the Order context. The default procedure priced the same Orders at list
[Measured: 2026-11-29, 264, fresh scratch; a Number field, one org].

## Verify

1. Price a matching and a non-matching line through the clone (headless pricing as above, or
   Simulate in the builder) and compare `NetUnitPrice` against your golden numbers.
2. Price the same payload through the procedure the org runs, to confirm the baseline.
3. Re-price a real quote only after the clone is promoted; then query
   `NetUnitPrice` and `TotalPrice` on `QuoteLineItem`.

## Troubleshooting

Term values in this table are illustrative; the measured runs used a different term, except the 2026-11-29 criterion 9 measurements (second fresh scratch), made at 4 Annual; the +2% renewal line was at 1 Annual.

| Symptom | Cause | Fix |
|---|---|---|
| A 48-month line is not discounted | Its `SubscriptionTermUnit` is not `Months` or `Annual`, or `PricingTermUnit` is not `Annual` | Check the line's unit; add a criterion pair for the unit you sell in |
| A 48-month quote line is not discounted | The line has start and end dates but no `SubscriptionTerm` | Set `SubscriptionTerm` in the selling model's unit (4 `Annual`) ([Line inputs on real quotes](#line-inputs-on-real-quotes)) |
| Line total counts 48 terms | `SubscriptionTerm` 48 `Months` sent on an Annual selling model; Place saved it as 48 `Annual` | Same fix: 4 `Annual` |
| Group-ramp segment lines are not discounted | Each segment line carries a term of 1 | Add the `ItemRampIdentifier` IsNotNull criterion (14, or 12 without the header switch) |
| Pricing fails `Invalid criteria reference 14. Operands list size: 12` | Criteria not numbered 1..N | Renumber contiguously and fix the logic string |
| A header switch change has no effect | A header-only Place PATCH with `pricingPref` `System` did not reprice the lines | Reprice All in the line editor, or a Place PATCH with `pricingPref` `Force` |
| Discount applied twice on an amendment | Criterion 9 removed: an amended line given a 4 Annual term by a Place PATCH and Force-repriced took a second 6% without it [Measured: 2026-11-29, 264, second fresh scratch] | Keep `ItemPricingSource NotEquals 'LastTransaction'` |
| A renewal line of a 48-month asset gets the uplift but no second 6% | Criterion 9 skips lines from a Last Transaction asset: at a 4 Annual renewal term, on a renewal with no price revision policy and no uplift, it priced at 28,200 with criterion 9 and 26,508 without after a Force reprice [Measured: 2026-11-29, 264, second fresh scratch]. This repo makes Last Transaction the default source [Repo: force-app/main/default/flows/RLM_Update_Asset_Pricing_Source_if_Price_Revision.flow-meta.xml]. The +2% renewal line carried term 1 Annual [Measured: 2026-11-29, 264, fresh scratch], so the term criteria exclude it too [inferred]; it kept the original 6% only through its starting price (28,200 × 1.02). With a contract price on the quote, the renewal ends at the contract price [Measured: 2026-11-29, 264, fresh scratch] | Expected as built; see criterion 9 → renewals and Open questions |
| Totals do not move with the unit price | Group placed after the term pricing groups, or Subscription Price reads `ListPrice` | Move it before `Applyproratedpricingtotermdefinedlines`; bind Subscription Price's Net Unit Price to `NetUnitPrice` |
| Off by a cent | Single `ROUND`, or no `ROUND` | Keep both: `ROUND(ROUND(NetUnitPrice, 2) * 0.94, 2)` |

## Route (a): Price Adjustment Matrix

The matrix route worked with an SObject-sourced decision table and not with a CSV table filled with the repo toolkit's uploader before it sent a file-import version (cause below). Bands as rows of a custom
object (term years as a Number field, adjustment type and value as fields), the table built on that object,
registered on the pricing recipe as a Price Adjustment Matrix table, and the matrix input bound to
`ItemSubscriptionTerm`: lines at 1 to 5 Annual priced 3%, 5%, 5%, 6% and 6% off, one row resolving per line
[Measured: 2026-11-29, 264, fresh scratch, one org]. The same bands in a toolkit-built CSV table applied nothing: the step ran with
the term passed and returned no adjustments, with no error. The decision-table lookup API returned No Match for
every CSV table tried (Number/Number, String/String and Number/String input and output types, plus an all-String table, after a refresh, rows listed by the data endpoint and the version
active) and Single Match for the SObject tables; the recipe mapping has no output
column fields to map, and the column data type did not matter. The
platform stored every toolkit-built CSV table as versioned [Measured: 2026-11-29, 264, fresh scratch, one org]. Later, toolkit-loaded rows answered No Match again
on the third org, while a table built and filled in Setup matched. The cause: the uploader posted the rows without a
file-import version, so they never reached the Active version the lookup reads. It now sends the version, and its rows
answer Single Match [Measured: 264 scratch org, 2026-11-30]; the full account is in
[`../../../decision-tables/references/authoring-and-data-model.md`](../../../decision-tables/references/authoring-and-data-model.md) → CSV Based tables.
The term bands themselves were measured only over the SObject table; a CSV table loaded by the fixed uploader is
expected to work for them but was not priced. [Open: term bands in a CSV table loaded by the fixed uploader]

An Override row set the line's net to the row's value: a matrix row (a zone + SKU table, not a term-band table) with
adjustment type `Override` and value 27,000 priced a line
whose list is 30,000 at 27,000, headless and on a saved quote (Place, `pricingPref` System, procedure set in Revenue
Settings), beside a Percentage row in the same table that took
its 10% off (one matching row, Output Resolution off; under STACK an Override row errors, see [price-adjustment-matrix.md](./price-adjustment-matrix.md#rules-and-limits)) [Measured: 2026-11-29, 264, third fresh scratch; SObject-sourced table]. The line carried no earlier
discount, so whether an Override replaces one was not measured; it likely does [inferred]. Use
Percentage rows for a discount off a negotiated net. [Open: price a line that carries a manual discount through an
Override row and read whether the discount survives]

When the bands must be data (for example 12–23 months 3%, 24–47 months 5%, 48+ months 6%), use a
Price Adjustment Matrix over a custom decision table whose input columns are keyed on the term
[Help: ind.pricing_add_the_price_adjustment_matrix_element.htm,
ind.pricing_calculate_product_prices_using_price_adjustment_matrix.htm]. It needs a decision table
registered on the pricing recipe and refreshed after each band change, and each line must resolve to
exactly one row unless Output Resolution is on
([`price-adjustment-matrix.md`](price-adjustment-matrix.md)). Make the bands non-overlapping so one row resolves per line.

## Open questions

- One Time lines were not in the 2026-11-10 run. With criterion 11 in place they priced without
  error on 2026-11-11 ([Line inputs on real quotes](#line-inputs-on-real-quotes)).
  Removing criteria 1 and 11 and pricing a One Time line that passes every other criterion (term 4 Annual) gave no
  line error and an unchanged price, alone and beside a Term Defined line that took the discount in the same
  request [Measured: 2026-11-29, 264, fresh scratch]. The pricing result returned the One Time line's
  `PricingTermUnit` as an empty string [Measured: 2026-11-29, 264, fresh scratch]; a Term
  Defined line whose pricing result echoed `ItemPricingSource` as an empty string passed criterion 9 (NotEquals) and took the discount with no error [Measured: 2026-11-29, 264, fresh scratch] [Open: whether ItemPricingSource reaches the filter as null or as empty text; probe with IsNull/IsNotNull groups as for PricingTermUnit]. An unchanged price still cannot tell a silent drop from a non-match.
  A later run compared a saved One Time quote line (Place, `pricingPref` System, procedure set in Revenue Settings)
  with the same line headless, through probe groups keyed
  on the line's SKU [Measured: 2026-11-29, 264, third fresh scratch]:
  - On both, a group filtering `PricingTermUnit` IsNull took the line and one filtering IsNotNull did not, although
    the headless result echoes the tag as an empty string. That the filter reads it as null, not empty, is the
    likely reading [inferred].
  - The saved line kept no term: Place stored `SubscriptionTerm` and `SubscriptionTermUnit` empty though 4
    Annual was sent, and the line's `PricingTermUnit` field was empty.
  - Through the overlay with criteria 1 and 11 removed (rebuilt on this org, a different clone from the probes),
    Revenue Settings pointed at it, the saved One Time line
    priced at list with no error and the quote completed pricing. A 4 Annual Term Defined line on the same quote
    took the 6%.

  On a saved line, criteria 3 and 4 likely exclude a One Time line already, because it carries no term
  [inferred]. On the headless line, which carried the term, the unguarded overlay (one clone per org) priced it at list with no error
  [Measured: 2026-11-29, 264, fresh scratch, two orgs]. No measured case needed criterion 11. Keep it before criterion 2 as a cheap precaution: the Configuration
  section traces an interpreted filter path (missing-values error) and a compiled one (silent drop) [Platform
  behaviour, traced; see [Configuration](#configuration)].
  [Open: rerun the measured headless One Time line through the unguarded clone with debug logging and read which filter path ran]
- What a Place-created line and a UI group-ramp segment line carry is measured
  ([Line inputs on real quotes](#line-inputs-on-real-quotes)). Which `SubscriptionTermUnit` the
  line editor writes when a rep adds a line by hand was not measured; check a real quote line
  before relying on one.
- Renewal behavior (criterion 9). Measured through the term clone with Revenue Settings pointed at it: an asset sold at 4 Annual (net 6% off) and one
  at 3 Annual (no discount) were renewed as-is with a Flat policy and a 2% uplift. The renewals priced at the sold
  price x 1.02: the 4-year renewal started from the sold net, which already included the 6% (28,200 x 1.02,
  illustrative list 30,000), so the renewal added only the 2% uplift and not a second 6%; the 3-year one started from
  30,000 (30,000 x 1.02). The group added nothing to either renewal line, and the same renewal quotes priced
  identically under the default procedure. The renewal line carried a term of 1 Annual, the renewal term [Measured: 2026-11-29, 264,
  fresh scratch], so the term criteria would also exclude it [inferred]. With a pricing contract on the
  renewal quote (contract price 25,000, list 30,000) both renewals ended at the contract price, with neither the uplift
  nor the carried 6%, under the term clone and the default procedure alike; activating the contract refreshed the
  contract pricing table by itself [Measured: 2026-11-29, 264, fresh scratch]. One oddity, not chased: after the
  default-procedure reprice, one renewal line (of an asset that also had an unordered cancellation quote) read back
  with its own unit price from the price book and no `QuoteLineDetail` row.
  Amendments and the isolation of criterion 9 are measured: an amended line of a 4 Annual asset kept the sold net,
  read as created, through the clone (it carried a Last Transaction source and no `SubscriptionTerm`); given a 4 Annual term by a Place PATCH, it, and a Last Transaction renewal at a
  4 Annual renewal term (the asset's `RenewalTerm` set by update; no price revision policy, no uplift), kept the sold
  net through the clone and took a second 6% through a copy without criterion 9 after a Force reprice [Measured:
  2026-11-29, 264, second fresh scratch]. None was ordered. The list-price-asset amendment was read only as created; see the Open in [Configuration](#configuration). A list-price-asset renewal at 4 Annual (`PricingSource`
  and `RenewalTerm` set by update) priced at list at creation and took the 6% once after a Force reprice through the
  clone; a 1 Annual one was not Force-repriced [Measured: 2026-11-29, 264, second fresh scratch]. Why creation pricing missed the group is open
  ([Configuration](#configuration), criterion 9 → renewals).
  On an as-is renewal the parent `NetUnitPrice` is null and the price sits on `QuoteLineDetail`
  ([`../../../pricing-wiring/references/price-revision-cpi.md`](../../../pricing-wiring/references/price-revision-cpi.md)), so
  read `NetUnitPrice` there, or on the lines of a headless response. Also
  open: whether a renewal should earn the 6% at all, and if so how to avoid taking it twice when
  the starting price already includes an earlier 6%. That is a business rule to settle with the
  source; no design for it was built or measured. The headless response did
  carry a waterfall entry for the formula step (input `NetUnitPrice` 855 on line 1, an illustrative amount); how it
  shows in the quote's waterfall UI was not checked.
