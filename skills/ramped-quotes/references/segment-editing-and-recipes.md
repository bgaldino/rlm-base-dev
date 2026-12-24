# Ramped Quotes — Segment editing, Browse Catalogs order and rule recipes

Measured on harness-built 264 orgs with Ramp Deals for Groups, Multiple Ramp Schedules and Trial Segments on.
Tags: `[Measured: <date>, <release>, <org shape>]`; `[Platform behaviour, traced]` = read from how the platform implements it, not measured in an org; `[Open: <what to run>]` = untested. Read [ui-group-ramp.md](ui-group-ramp.md) for the base UI build and
[bundle-children-lifecycle.md](bundle-children-lifecycle.md) for bundles.

## Browse Catalogs from a segment row

- **Order.** Segment row, Browse Catalogs: catalog picker, Next, scope (Current Segment Only / Current and Subsequent
  Segments), Next, product list. The scope comes before the configurator opens, so Configure plus Save & Exit cannot skip
  it. Current and Subsequent starts at the selected segment, which need not be the first, and adds the configured bundle to it and every later segment; Current Segment Only adds non-ramped lines in
  that segment only. Adding a line to a segment is not the same as assigning ramp identifiers: depending on its shape, a bundle can land in every segment with no line stamped (see [ui-group-ramp.md](ui-group-ramp.md) step 4). Later quantity edits stay in the segment they are made in. A custom Discover Products flow without the
  Help flow update for ramped segments keeps the old order (segment screen after the list) [Measured: 2026-12-15, 264.15.3,
  ent-r1 harness build].
- **A new test catalog shows no products** in Browse Catalogs until `Price_Book_Entry_Decision_Table_v2`,
  `RLM_ProductCategoryQualification` and `RLM_ProductQualification` have refreshed ([decision-tables](../../decision-tables/SKILL.md))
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
  format: [asset-lifecycle-changes → lifecycle-recipes.md](../../asset-lifecycle-changes/references/lifecycle-recipes.md).

## Segment actions: in-org Apex and the Place graph

`groupRampAction` values: `AddProducts`, `DeleteProducts`, `EditGroup`, `EditRampSchedule`, `DeleteSegment`,
`ConvertToNonRampedGroup` (`apex-enum-revsalestrxn-grouprampactionenum.md`) [Platform behaviour, traced].
One group-ramp action runs per Place call [Platform behaviour, traced].

- **In-org Apex carries the action as the last argument of `PlaceSalesTransactionExecutor.execute`.** Two overloads take the action. Use "the 8-argument
  overload ending in `GroupRampActionEnum`": `execute(graph, pricingPref, configExecution, configOptions, contextId, taxPref, persistPref,
  RevSalesTrxn.GroupRampActionEnum.<Value>)`. The 9-argument overload adds `catalogRatesPref` right after `contextId`, before `taxPref`
  (`..., contextId, catalogRatesPref, taxPref, persistPref, action`), and the dev guide says Usage Selling must be enabled for it
  (`apex-class-revsalestrxn-placesalestransactionexecutor.md`). The other 8-argument overload, `(..., contextId, catalogRatesPref, taxPref,
  persistPref)`, also needs Usage Selling and carries no action. The enum is permission-gated on Usage Selling internally, so
  whether the action-ending 8-argument overload avoids the Usage requirement is [Open: run it on an org without Usage Selling]: it was run only on a Usage-enabled org, and recommending it for a Usage-free org is inferred from the signature, not measured. The two 8-argument overloads differ only in their last types, so a call with literal `null`s is inferred to be ambiguous from the two signatures (not executed) [Platform behaviour, traced]; passing typed variables (`RevSalesTrxn.PersistPreferenceEnum persistPref = null;`, and for the 9-argument overload `catalogRatesPref` likewise) resolved [Measured: 2026-12-19, 264, ent-r0 harness build, new quote]. `configOptions` must be non-null
  (`new RevSalesTrxn.ConfigurationOptionsInput()`; the platform does not null-guard it); `persistPref` may be null (the platform null-guards it) [Platform behaviour, traced]. Measured: `EditGroup` through the 8-argument overload
  ending in the action and `EditGroup`, `DeleteSegment` and `ConvertToNonRampedGroup` through the 9-argument overload changed the groups and lines as read back [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
  A refused in-org Place call does not throw: the anonymous Apex finishes successfully and only the returned `PlaceSalesTransactionResponse` shows the refusal (here `isSuccess` false with an `errorResponse` entry) [Measured: 2026-12-19, 264, ent-r0 harness build, new quote]. Check it after every call and fail on a top-level `errorCode`, a non-empty `errorResponse` or `isSuccess` false, as in [build-sequence.md](build-sequence.md) → Check the response body. For accepted `EditGroup`, `DeleteSegment` and `ConvertToNonRampedGroup` calls from Apex, `Quote.CalculationStatus` already read `CompletedWithPricing` on the first read, before and after the call [Measured: 2026-12-19, 264, ent-r0 harness build, new quote]. A refused delete left `GroupRampConfigurationFailed` in every measured case, but an accepted call may already read settled, so status alone is not the outcome check and polling it is not the check; read the group and line records back. `AddProducts`, `DeleteProducts` and `EditRampSchedule` are traced only, not run in-org. Dates passed as ISO strings (`'2027-01-01'`) were accepted [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
- **Clone from Apex:** `ConnectApi.CloneSalesTransactionConnect.cloneSalesTransaction` with `CloneSalesTransactionInputRepresentation`
  (`salesTransactionId`, `recordIds` = the group, `options` = `ConnectApi.CloneOptionsInputRepresentation` with `lineScope = ConnectApi.LineScopeEnum.AllLines`; the result type is `ConnectApi.CloneSalesTransactionOutputRepresentation`) works in the same anonymous Apex right after an in-org place: it returned
  success and added a `Year 1 - Year 2` segment dated 2028-01-01..2028-12-31 [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]. The class is visible only when `enableCoreCPQ` and `enableTransactionCloning` are on ([mcp-integration](../../mcp-integration/SKILL.md), [deep-clone.md](../../quote-negotiation-rounds/references/deep-clone.md)). The standard `deepCloneSalesTransaction` invocable is blocked from Apex and
  REST (Flow only; see [deep-clone.md](../../quote-negotiation-rounds/references/deep-clone.md)). The REST route `POST /connect/rev/sales-transaction/actions/clone`
  (`sf api request rest`) also worked from outside the org [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]; see [measured-api-recipes.md](../../rlm-business-apis/references/measured-api-recipes.md).
- **Use the record's own Id as each `referenceId`** (Quote anchor and group). `ConvertToNonRampedGroup` with a label such as `"g"`
  returned success and changed nothing (`IsRamped` stayed true); with the Id it set `IsRamped=false`, cleared `SegmentType`, and cleared
  `RampIdentifier` and `SegmentIdentifier` on the group's lines [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]; it also cleared `SegmentName` on the lines and kept the group's and lines' dates and `SortOrder` [Measured: 2026-12-19, 264, ent-r0 harness build, new quote].
- **`DeleteSegment`: send the group and every line in it, each with `method: DELETE`.** The measured request had the Quote as a `PATCH` record and the group as a `DELETE` record, each with its own Id as `referenceId`, and no `action` attribute; the lines were added as further `DELETE` records. Observed on 264.15.6: the group alone
  was accepted and deleted the group, but left its line ungrouped (`QuoteLineGroupId` null) and still ramp-stamped, dated in the deleted
  segment [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]. The platform cascades the child-line deletes only when an internal ramp-extension-on-amendment setting is on, so the setting being off would explain the orphan; its state on the org was not read. The platform also identifies deleted groups by each record's `referenceId`, a second reason for the Id rule above [Platform behaviour, traced].
  The dev-guide delete example (`connect-requests-group-ramp-action-input.md`, "JSON Example to Delete a Segment") sends the Quote `PATCH` and the group `DELETE` with `"action": "DeleteGroup"` in the group's attributes, and no lines; that `action` attribute was not sent in the measured runs and its effect is untested;
  send the lines too so the result does not depend on the ramp-extension setting. The dev guide says `DeleteSegment` deletes the first or last
  segment only (`apex-enum-revsalestrxn-grouprampactionenum.md`). The platform's delete path runs a gap and overlap check over the surviving
  segments. A refused delete most likely surfaces with the generic gap-or-overlap message rather than a delete-specific one [Platform behaviour, traced]. With that setting off, the platform checks only for gaps and deletes only the last segment. Deleting the last segment works [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote] [Measured: 2026-12-19, 264, ent-r0 harness build, new quote]. Deleting a middle segment (2028 of 2027, 2028, 2029) is refused, which agrees with the dev guide's first-or-last-segment limit: it was refused in four request shapes (Apex group plus line through the 9-argument overload; REST place with `groupRampAction: DeleteSegment`; Apex group alone; a ramp whose segments sit under a schedule parent group), always with the generic message "Adjust the dates such that the start date of each segment is 1 day after the end date of its previous segment.", and nothing was deleted [Measured: 2026-12-19, 264, ent-r0 harness build, new quote]. A refused delete leaves the quote with `CalculationStatus` `GroupRampConfigurationFailed`, still set about 3.5 minutes later [Measured: 2026-12-19, 264, ent-r0 harness build, new quote]; how to clear it was not measured, so discard the quote or rebuild from a clean one. An earlier run appeared to delete a middle segment; that run's own records indicate its first delete removed the then-last segment, so the second delete ran on what had become the last one (not re-measured).
  Practice: delete the last segment first, then run the `DeleteSegment` read-back ([group-action-read-back.md](group-action-read-back.md)).
- **`ConvertToNonRampedGroup`** is limited to the first or last segment by the platform, which otherwise refuses the unramp action [Platform behaviour, traced]. On segment 1 it
  worked with later segments still present (they stayed ramped); on a one-segment ramp it left a plain group
  with its line unstamped and its dates unchanged [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
- **Segment dates are inclusive and contiguous.** A segment ends the day before the next starts, for example 2027-01-01 to
  2027-12-31 then 2028-01-01 (the platform's gap check) [Platform behaviour, traced]. Clones came back
  2028-01-01..2028-12-31 and 2029-01-01..2029-12-31 [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
  Where the Yearly end-date check applies (not measured): it compares the end with the anniversary minus one day, shifted around 28 and 29 February, so a start of 2027-01-01 gives an end of 2027-12-31 [Platform behaviour, traced].
  - **`EditGroup`** checks each Yearly segment it ramps and refuses a mismatched end date; it does not run the gap and overlap check. It skips the check only for the last segment when that same internal setting is on and the group has amendment or no-change lines and no cancel lines, so a new quote is always checked.
  - **`EditRampSchedule`** runs the gap and overlap check but skips it for the last segment when that setting is on, for the first segment of an amendment whose start date changed (Flexible Start Dates; only for amend or no-change lines), and for segments the request did not edit [Platform behaviour, traced].
  - **`DeleteSegment`** runs the same gap and overlap check with the last segment allowed to extend and no edited segments; the Yearly end-date check belongs to `EditGroup`, so it does not apply here [Platform behaviour, traced].
  The rule that segment 1 sent to EditGroup is exactly 365 days and contains no 29 February comes from Help and is probably the EditGroup Yearly check above (skipped under the condition above), not measured (see [build-sequence.md](build-sequence.md); pick another
  start or use `Custom`). [Open: send the anniversary-based end date for a segment 1 that contains 29 February to EditGroup on a new quote and record the result].
- **Proportional scaling on a One-Time or Evergreen child** is refused with "Group ramping is not allowed for One-Time/Evergreen
  child with Proportional QSM : <product>." [Platform behaviour, traced]; this is the expected text, not an observed one. Not reproduced live: no Term-root bundle with such a
  child exists in the harness build.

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
