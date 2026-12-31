# Promotions — Matching, Capable Lines and Ties

Which lines a promotion can apply to, which of several promotions wins, and how to read a skipped line.
Create and verify calls: [create-apply-verify.md](create-apply-verify.md).

## The promotion-capable-line condition

A quote line gets a `Category = 'Promotion'` recommendation only if its pricing procedure contains a
promotion element. A line whose recommendation reads "No Promotion element found in default Pricing
procedure" is structurally unmatchable: no promotion, however configured, fixes it.
[Measured: 2026-09-08, 264, demo org, not a fresh build] In a Revenue Cloud procedure the element is
`PromotionExecution`; the import refused the variant `GPMPromotionExecution` there. See
[../../pricing-procedures/references/elements/promotion-execution.md](../../pricing-procedures/references/elements/promotion-execution.md).
[Repo: skills/pricing-procedures/references/elements/promotion-execution.md]

Before creating a promotion, find the lines that can match: refresh once and query the recommendations.

```sql
SELECT QuoteLineItemId, Category, Status, Reasoning
FROM QuoteLineItemRecommendation
WHERE QuoteLineItem.QuoteId = '<QuoteId>' AND Category = 'Promotion'
```

`Applied` rows are capable and matched. A `Skipped` row with "No Promotion element" is not capable. Other
`Skipped` reasons seen [Measured: 2026-12-30, 264, scratch, one org]:

- "Global Promotions Revenue Cloud Integration is not enabled on this org": promotions are not set up yet.
- "No promotion applicable for this QLI Id.": no active promotion in the library the pricing procedure's
  Promotion Execution step reads matched the line (seen with the promotion in another library, and after
  a revert).
- "Stacked promotion strategy is not supported by this insight step": that library's Line Rewards group
  is `Stacked`.

[Open: other reason texts; control: the three texts above on the same quote]

## What a match depends on

- Scope: product (`scope SimpleProduct` with the product) or category (`scope Category`, see
  [create-apply-verify.md](create-apply-verify.md#target-a-category-instead-of-a-product)), plus the selling
  model in the reward. The measured product promotions had no `PromotionQualifier` or `PromotionTarget` rows;
  scoping lived in the compiled rule and one `PromotionProduct` junction row.
  [Measured: 2026-09-08, 264, demo org, not a fresh build]
- Active promotion inside its date window. [Measured: 2026-09-08, 264, demo org, not a fresh build]
  The measured promotions ran from the build date to a far-future end date.
  [Measured: 2026-09-08, 264, demo org, not a fresh build]
- Selling model: the measured promotions were scoped to one term-defined selling model; a line on another
  selling model was not tested. [Open: apply a promotion scoped to model A to a line on model B; control:
  the same line on model A]
- Coupon: the measured promotions were `isAutomatic false` with a coupon code and still applied through
  the recommendation engine without a code being entered.
  [Measured: 2026-09-08, 264, demo org, not a fresh build]

## Which promotion wins

Competing promotions on a line share `ExclusivityType` and `DiscountOrder` values. In the measured
org they were `Class` and `MostExpensive`; the engine applied the most favorable discount (this was a library on
the cart context; under `FirstEligiblePromotion`, see the runbook's Known limitations), and the
`Reasoning` of the winner names the losers: "Alternative promotions, including [<Name> (coupon <C>)] were
not applied because they offer a less favorable discount."
[Measured: 2026-09-08, 264, demo org, not a fresh build]

| Situation | Outcome | Action |
|-----------|---------|--------|
| New promotion offers a larger discount than the incumbent | New one wins; the incumbent stays active | None |
| Equal discount | Winner not deterministic; `PriorityNumber` did not break the tie | Deactivate the incumbent so the new one is the sole candidate |
| Smaller discount | Incumbent wins | Raise the discount or deactivate the incumbent |

Table row 1 and 3 follow from the most-favorable rule [inferred]; row 2 is
[Measured: 2026-09-08, 264, demo org, not a fresh build].

Deactivate by `PATCH /sobjects/Promotion/<IncumbentId>` with `{"IsActive": false}`; revert reactivates
it. The `manage_promotions` task does both from the definition's `deactivateOnApply` list. A revert with
`quote_id` also reprices the quote with Force, unless the promotion is missing or left active, and the request
covers the whole quote, not only the promoted line [Repo: tasks/rlm_promotions.py]. What was measured is a
one-line quote. [Measured: 2026-12-30, 264, scratch, one org]

## Size the discount for the story

A promotion changes quote totals, and a large discount can move them materially. Size the amount for the
totals the test relies on, or state the new total up front.
[Measured: 2026-09-08, 264, demo org, not a fresh build]

## Reading the result

| Field | Meaning |
|-------|---------|
| `Category` | `Promotion` or `QuantityUpdate`; this skill concerns `Promotion` |
| `Status` | `Applied` or `Skipped` |
| `RecommendedPromotionId` | The winning `Promotion` row |
| `Reasoning` | Engine text: winner, coupon, discount, losing alternatives |
| `CalculationDetail` | JSON with the engine's numbers |

[Measured: 2026-09-08, 264, demo org, not a fresh build]

Quantity recommendations come from the asset-action history of the account, not from promotions; changing
a promotion does not change them. [Measured: 2026-09-08, 264, demo org, not a fresh build]
