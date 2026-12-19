# Ramped Quotes — Segment editing, Browse Catalogs order and rule recipes

Measured on harness-built 264 orgs with Ramp Deals for Groups, Multiple Ramp Schedules and Trial Segments on.
Tags: `[Measured: <date>, <release>, <org shape>]`. Read [ui-group-ramp.md](ui-group-ramp.md) for the base UI build and
[bundle-children-lifecycle.md](bundle-children-lifecycle.md) for bundles.

## Browse Catalogs from a segment row

- **Order.** Segment row, Browse Catalogs: catalog picker, Next, scope (Current Segment Only / Current and Subsequent
  Segments), Next, product list. The scope comes before the configurator opens, so Configure plus Save & Exit cannot skip
  it. Current and Subsequent starts at the selected segment, which need not be the first, and adds the configured bundle to it and every later segment; Current Segment Only adds non-ramped lines in
  that segment only. Adding a line to a segment is not the same as assigning ramp identifiers: depending on its shape, a bundle can land in every segment with no line stamped (see [ui-group-ramp.md](ui-group-ramp.md) step 4). Later quantity edits stay in the segment they are made in. A custom Discover Products flow without the
  Help flow update for ramped segments keeps the old order (segment screen after the list) [Measured: 2026-12-15, 264.15.3,
  ent-r1 harness build].
- **A new test catalog shows no products** in Browse Catalogs until `Price_Book_Entry_Decision_Table_v2`,
  `RLM_ProductCategoryQualification` and `RLM_ProductQualification` have refreshed ([decision-tables](../decision-tables/SKILL.md))
  [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **Gear.** The Configure gear in the segment product list follows the product's own term definition: disabled with no
  tooltip for a One-Time root bundle and a standalone One-Time product; enabled for a Term root even with a default
  One-Time child, including one the server then leaves unstamped (non-editable Proportional child). A non-rampable
  bundle can still be configured from the line's row menu, but its answers do not carry to later segments (the copies are
  unstamped) [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **Cart delete.** The Browse Catalogs cart ("View Quote Group Lines") disables Delete for every line in a ramped group
  for both scope options; a non-ramp quote's cart is active. In the line editor the row Delete is offered and Bulk Delete
  is disabled on a ramp quote [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **Configure first, then clone.** To give a non-rampable configured bundle to later segments: add it to a segment with
  Current Segment Only, configure it from the line, then Clone Segment with **All Line Items** (set the radio with a real
  pointer click; the default Only Ramped Line Items copies nothing for unstamped lines). The clone carried the configuration and the unticked child, unstamped [Measured: 2026-12-15, 264.15.3, ent-r1
  harness build].

## Editing segments

- **Per-segment group attributes.** With group ramps each segment holds its own attribute value; a change made in
  segment N cascades to later segments, so configure first to last (a later edit of an earlier segment overwrites the
  later ones, the earlier ones stay). A line ramp of the same product keeps one configuration for all segments
  [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **Segment names.** A line's `SegmentName` is set at clone time and does not follow a rename of its group (API-built
  quotes; UI-built schedules name segments themselves) [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **Date edits.** An `EditGroup` date change restamps that segment's `RampIdentifier`, breaking continuity; Custom clones
  copy the first segment's day length. Use Edit Ramp Schedule for date changes. In the guided Create Ramp Schedule flow a
  Custom edit does not shift later segments and the no-gap validation blocks creation [Measured: 2026-12-15, 264.15.3,
  ent-r1 harness build].
- **Trial segment.** A Free Trial segment on a product with no Free Trial product ramp segment passes quote and order
  and fails at activation ("The segment type for this FreeTrial line item isn't valid for ramps"); there is no quote-time
  check, so confirm the product's segments first [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
- **Flexible Start Dates (amendment quotes).** With Multiple Ramp Schedules on, Edit Ramp Schedule is on the Ramp Schedule
  row (segment rows do not have it); Edit Start Date applies to the first segment only and Edit End Date to the last. A
  forward or backward move inside the first segment saves and reprices. The server enforces the asset-state-period window
  ("The effective date must be between the asset state period start date ... and end date ... for this segment"); the
  client refuses a year-2 date with a negative duration ("-N Day") and the modal stays open. The quote header `StartDate`
  does not follow the group's date [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Re-amend workaround and date
  format: [asset-lifecycle-changes → lifecycle-recipes.md](../asset-lifecycle-changes/lifecycle-recipes.md).

## Rule recipe: add a product to one segment only

A rule that adds a product (CML `require`) fires per group, so an ungated rule adds the product to every segment,
unstamped, and the order makes one asset per segment. To gate it to a segment:

1. A custom number field on `QuoteLineGroup` and a record-triggered flow that numbers the ramp segments 1..N by start
   date. `SortOrder` is not an index: it is path-dependent (-999999999 and up on the API path, 1/2/3 with the schedule
   parent at 0 on the UI path), `SegmentIdentifier` is random and `IsPrimarySegment` was false on all three segments.
2. A context attribute and tag hydrated through a `QuoteEntitiesMapping` traversal `QuoteLineItem.QuoteLineGroup ->
   QuoteLineGroup.<field>` (insert-only on an active definition), plus an input-only order mapping row.
3. A `QuoteGroup` `require` conditioned on that number being 1. On a three-segment ramp the gated product landed in
   segment 1 only and ordered into one asset with one period; the ungated control added all three
   [Measured: 2026-12-16, 264.15.3, ent-r1 harness build]. The gate was not run on a UI-built quote, amend or renew.

## Early ramped renewal refusals

- A renewal with a new ramp schedule (`rampOptionsDetails`) must start inside the original lifecycle (after the end is
  refused) [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Ramp options on renew are supported only for an
  early renewal (a known platform limitation); a plain renewal of an expired asset is documented
  [Help: ind.qocal_renew_expired_assets.htm], and a plain Connect `renew` of a ramped bundle with a one-time child,
  starting after the asset end, worked [Measured: 264, scratch, one org; date not recorded]
  ([bundle-children-lifecycle.md](bundle-children-lifecycle.md#runbook-group-ramped-bundle-with-a-one-time-or-evergreen-child)).
- A group-ramped bundle with a One-Time or Evergreen child is refused even when the child is limited to segment 1.
- A plain early renewal of a ramp-stamped asset is refused; use Create a Ramp Schedule
  [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. An unstamped UI-built root bundle took a plain early
  renewal quote [Measured: 2026-11-29, 264, second fresh scratch] (see
  [bundle-children-lifecycle.md](bundle-children-lifecycle.md#renewal)).
