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

## What the pattern files cover

Three files under `elements/` combine existing elements instead of documenting one:

- [`elements/commitment-term-discount.md`](elements/commitment-term-discount.md): a
  commitment-term discount (annual Term Defined lines committed 48+ months get a further
  percentage off) built from a List Group filter and Formula-Based Pricing: tags, filter logic,
  rounding, placement before term pricing, the overlay, a measured headless-pricing result, what
  real quote lines must carry (term in the selling model's unit, ramp lines, a header switch), and
  the Price Adjustment Matrix alternative, plus rounding before a negotiated discount. Read it when
  a discount depends on the subscription term.
- [`elements/root-answer-child-price.md`](elements/root-answer-child-price.md): a child line's
  price driven by an answer on the bundle root (for example a regional uplift on some children):
  the documented routes (CML `parent()` into a price-impacting child attribute, Formula-Based
  Pricing over a header tag, a Price Adjustment Matrix), each cited; routes 1 to 3 measured (route 3 worked over an SObject-sourced decision table; rows loaded into a CSV table with the repo toolkit returned no rows [Measured: 2026-11-29, 264, fresh scratch, two orgs], while rows in a table built and filled in Setup matched and priced [Measured: 2026-11-29, 264, fresh scratch, one org]; the toolkit rows had been posted without a file-import version, which the uploader now sends; see `../../decision-tables/references/authoring-and-data-model.md` → *CSV Based tables*).
- [`elements/price-revision-compound-uplift.md`](elements/price-revision-compound-uplift.md): compound ramp uplift on Price Revision: prerequisites, ramp-path bindings, tracked
  default vs the 264 template, the compounding arithmetic, rounding after the uplift, and what
  can't compound.
