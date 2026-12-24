# Pricing Procedures: Worked Examples

> Sub-file of `skills/pricing-procedures/SKILL.md`. Release 264 / API v68.0. Source tags are defined there.

**Partner can't get Aggregate Price to work.** Read
[`elements/aggregate-price.md`](elements/aggregate-price.md) → *Troubleshooting*. Check
that the Output and GroupBy tags are at the same context level, that the step sits
after DDS in a procedure with one, or after Derived Price otherwise (a procedure with DDS rejects any other step after it except Aggregate or Rounding), that derived-price
lines are excluded with the Where conditions on `DerivedPricingAttribute` (keep them even when
Pricing Setting maps `IsDerived`, which also makes the engine drop derived lines [Platform behaviour, traced]), that Write Back (a filter on which lines receive the
result) isn't combined with Roll Up, which ignores it, and that the result is read from Simulate
JSON (it is not in the waterfall).

**Add a header margin percent.** Don't add a trailing formula step: in a procedure with DDS it is
rejected after DDS and stale before the aggregates. Use a record formula field over the aggregated
cost and margin. See [`procedure-anatomy-and-ordering.md`](procedure-anatomy-and-ordering.md)
→ *Rule 1* and the margin caveat.

**Quantity discount by bands.** Choose Volume Discount (the whole quantity priced at the
band it reaches) or Tier Discount (each band priced separately) with
[`elements/volume-and-tier-discount.md`](elements/volume-and-tier-discount.md). Then
refresh the adjustment-tier decision table before you Simulate. Units added on an amendment
don't re-band as shipped; that file has the measured overlay that makes them.

**Extra discount for a long commitment term.** No pricing element is built for term-based discounts.
Use a List Group whose filter selects the long-term lines and whose Formula-Based Pricing step
rewrites `NetUnitPrice`, placed before the term pricing groups. The filter, formula and placement
are in [`elements/commitment-term-discount.md`](elements/commitment-term-discount.md), measured
live on 264.

**Compound ramp uplift is flat.** Read [`elements/price-revision-compound-uplift.md`](elements/price-revision-compound-uplift.md)
→ prerequisites. A blank Uplift Method silently gives a standard (non-compound) uplift.
