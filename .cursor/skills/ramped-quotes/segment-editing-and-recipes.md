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

## Segment actions: in-org Apex and the Place graph

`groupRampAction` values: `AddProducts`, `DeleteProducts`, `EditGroup`, `EditRampSchedule`, `DeleteSegment`,
`ConvertToNonRampedGroup` (core-264-public p4/264-patch `core/revenue-place-sales-transaction-impl/apex/revsalestrxn/GroupRampActionEnum.apex:18-23`).
One group-ramp action runs per Place call (`core/revenue-place-sales-transaction-impl/java/src/revenue/place/sales/transaction/impl/handlers/GroupRampActionHandler.java:144-163`, `executeAction`; same module's `docs/llm_wiki/features/group-ramp/overview.md`, "Key Constraints").

- **In-org Apex carries the action as the last argument of `PlaceSalesTransactionExecutor.execute`.** Core module
  `core/revenue-place-sales-transaction-impl/` (core-264-public p4/264-patch); the Apex class is `apex/revsalestrxn/PlaceSalesTransactionExecutor.apex`. Two overloads take the action. Use "the 8-argument
  overload ending in `GroupRampActionEnum`": `execute(graph, pricingPref, configExecution, configOptions, contextId, taxPref, persistPref,
  RevSalesTrxn.GroupRampActionEnum.<Value>)` (minApiVersion 260). The 9-argument overload adds `catalogRatesPref` right after `contextId`, before `taxPref`
  (`..., contextId, catalogRatesPref, taxPref, persistPref, action`), and the dev guide says Usage Selling must be enabled for it
  (`apex-class-revsalestrxn-placesalestransactionexecutor.md`). The other 8-argument overload, `(..., contextId, catalogRatesPref, taxPref,
  persistPref)`, also needs Usage Selling and carries no action. Core's `GroupRampActionEnum.apex:15-16` puts `@PermGuard('Cpq.orgHasCoreUsageCPQ')` on the enum, so
  whether the action-ending 8-argument overload avoids the Usage requirement is [Open: run it on an org without Usage Selling]: it was run only on a Usage-enabled org, and recommending it for a Usage-free org is inferred from the signature, not measured. `configOptions` must be non-null
  (`new RevSalesTrxn.ConfigurationOptionsInput()`; core `executePST` calls `configuratorOptions.convertToJavaObject()` unguarded); `persistPref` may be null (core `executePST` null-guards `persistPreferenceEnum`, `PlaceSalesTransactionExecutor.apex`). Measured: `EditGroup` through the 8-argument overload
  ending in the action and `EditGroup`, `DeleteSegment` and `ConvertToNonRampedGroup` through the 9-argument overload changed the groups and lines as read back [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
  `AddProducts`, `DeleteProducts` and `EditRampSchedule` are core-traced only (`GroupRampActionEnum.apex:18-23`), not run in-org. Dates passed as ISO strings (`'2027-01-01'`) were accepted [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
- **Clone from Apex:** `ConnectApi.CloneSalesTransactionConnect.cloneSalesTransaction` with `CloneSalesTransactionInputRepresentation`
  (`salesTransactionId`, `recordIds` = the group, `options.lineScope`) works in the same anonymous Apex right after an in-org place: it returned
  success and added a `Year 1 - Year 2` segment dated 2028-01-01..2028-12-31 [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]. The class is visible only when `enableCoreCPQ` and `enableTransactionCloning` are on ([mcp-integration](../mcp-integration/SKILL.md), [deep-clone.md](../quote-negotiation-rounds/deep-clone.md)). The standard `deepCloneSalesTransaction` invocable is blocked from Apex and
  REST (Flow only; see [deep-clone.md](../quote-negotiation-rounds/deep-clone.md)). The REST route `POST /connect/rev/sales-transaction/actions/clone`
  (`sf api request rest`) also worked from outside the org [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]; see [measured-api-recipes.md](../rlm-business-apis/measured-api-recipes.md).
- **Use the record's own Id as each `referenceId`** (Quote anchor and group). `ConvertToNonRampedGroup` with a label such as `"g"`
  returned success and changed nothing (`IsRamped` stayed true); with the Id it set `IsRamped=false`, cleared `SegmentType`, and cleared
  `RampIdentifier` and `SegmentIdentifier` on the group's lines [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
- **`DeleteSegment`: send the group and every line in it, each with `method: DELETE`.** The measured request had the Quote as a `PATCH` record and the group as a `DELETE` record, each with its own Id as `referenceId`, and no `action` attribute; the lines were added as further `DELETE` records. Observed on 264.15.6 (USA1016): the group alone
  was accepted and deleted the group, but left its line ungrouped (`QuoteLineGroupId` null) and still ramp-stamped, dated in the deleted
  segment [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]. Core cascades the child-line deletes only when `RAMP_EXTENSION_ON_AMENDMENT_GATER` is open
  (`GroupRampActionHandler.handleDeleteGroup`, `GroupRampDeleteHandler.appendCascadeChildLineDeletes`), so a closed gate would explain the orphan; the gate state on the org was not read. Core also builds `deletedGroupIds` from each record's `referenceId`, a second reason for the Id rule above.
  The dev-guide delete example (`connect-requests-group-ramp-action-input.md`, "JSON Example to Delete a Segment") sends the Quote `PATCH` and the group `DELETE` with `"action": "DeleteGroup"` in the group's attributes, and no lines; that `action` attribute was not sent in the measured runs and its effect is untested;
  send the lines too so the result does not depend on the gate. The dev guide says `DeleteSegment` deletes the first or last
  segment only (`apex-enum-revsalestrxn-grouprampactionenum.md`). Core's delete path runs a gap and overlap check over the surviving
  segments (`handleDeleteGroup`, `validateForGapsAndOverlaps`). `handleDeleteGroup` relabels the gap message as `InvalidDeleteSegmentAction` only inside a catch of `SalesforceGenericException`, but the util throws a plain `RuntimeException` (`gapOrOverlapBetweenSegment`), so a refused delete most likely surfaces as `gapOrOverlapBetweenSegment` and the `InvalidDeleteSegmentAction` relabel looks unreachable (traced, not measured). With the gate off core describes "gap validation
  only, last-segment-only deletion". Live, a middle segment's group and line delete leaving a gap (2027 and 2029 segments, none for 2028) was not
  refused [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote]. That contradicts the dev guide's first-or-last-segment limit (`apex-enum-revsalestrxn-grouprampactionenum.md`) as well as core's gap check. The non-refusal is unexplained: the gate does not account for it, because the gap check runs either way.
  Practice: delete the last segment first, then run the `DeleteSegment` read-back in `SKILL.md` → Org read-back.
- **`ConvertToNonRampedGroup`** is limited to the first or last segment in core (`handleUnrampGroup` calls
  `validateFirstOrLastSegment`, label `InvalidUnrampSegmentAction`; `java/src/revenue/place/sales/transaction/impl/util/PlaceSalesTransactionGroupRampUtil.java:169` in the same core module). On segment 1 it
  worked with later segments still present (they stayed ramped); on a one-segment ramp it left a plain group
  with its line unstamped and its dates unchanged [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
- **Segment dates are inclusive and contiguous.** A segment ends the day before the next starts, for example 2027-01-01 to
  2027-12-31 then 2028-01-01 (core gap check, `PlaceSalesTransactionGroupRampUtil.validateForGapsAndOverlaps`, `:94-156`, gap line `:150-153`; the util is `java/src/revenue/place/sales/transaction/impl/util/PlaceSalesTransactionGroupRampUtil.java`). Clones came back
  2028-01-01..2028-12-31 and 2029-01-01..2029-12-31 [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build, new quote].
  Where the Yearly end-date check applies (core-traced, not measured): it compares the end with `calculateYearlySegmentEndDate` (util `:750`: the anniversary minus one day, shifted around 28 and 29 February, so a start of 2027-01-01 gives an end of 2027-12-31).
  - **`EditGroup`** (`handleEditGroup`, `core/revenue-place-sales-transaction-impl/java/src/revenue/place/sales/transaction/impl/handlers/GroupRampActionHandler.java:651-943`) checks each Yearly segment it ramps and throws `invalidDatesForRampSegment` on a mismatch; it does not call `validateForGapsAndOverlaps`. It skips the check only for the last segment when `RAMP_EXTENSION_ON_AMENDMENT_GATER` is open and the group has amendment or no-change lines and no cancel lines, so a new quote is always checked.
  - **`EditRampSchedule`** (`handleEditSegment`, `:956-1309`) calls `validateForGapsAndOverlaps` (`:1268`, only when `checkForGapsAndOverlap` is set) with the gate state as `allowLastSegmentExtension`, so the check is skipped for the last segment when the gate is open, for the first segment of an amendment whose start date changed (Flexible Start Dates; `firstSegmentsWithStartDateChange` is filled only for amend or no-change lines), and for segments not in `editedGroupIds`.
  - **`DeleteSegment`** (`handleDeleteGroup`, `:1390`) calls the same util with `allowLastSegmentExtension` true and an empty `editedGroupIds`, so the Yearly check never applies to it; only the gap and overlap check runs.
  The rule that segment 1 sent to EditGroup is exactly 365 days and contains no 29 February comes from Help and is probably the EditGroup Yearly check above (`core/revenue-place-sales-transaction-impl/java/src/revenue/place/sales/transaction/impl/handlers/GroupRampActionHandler.java:853-857`, skipped when the condition at `:850` holds), not measured (see [build-sequence.md](build-sequence.md); pick another
  start or use `Custom`). [Open: send the anniversary-based end date for a segment 1 that contains 29 February to EditGroup on a new quote and record the result]; the `RAMP_EXTENSION_ON_AMENDMENT_GATER` state does not change `EditGroup` on a new quote.
- **Proportional scaling on a One-Time or Evergreen child** is refused with "Group ramping is not allowed for One-Time/Evergreen
  child with Proportional QSM : <product>." (label `GroupRampProportionalQsmNotSupportedForNonTermChild`, core
  `core/shared-labels/java/resources/sfdc/i18n/shared_core_ui_labels/industries-cpq.xml:790`). Not reproduced live: no Term-root bundle with such a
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
  early renewal [GUS: W-24139649]; a plain renewal of an expired asset is documented
  [Help: ind.qocal_renew_expired_assets.htm], and a plain Connect `renew` of a ramped bundle with a one-time child,
  starting after the asset end, worked [Measured: 264, scratch, one org; date not recorded]
  ([bundle-children-lifecycle.md](bundle-children-lifecycle.md#runbook-group-ramped-bundle-with-a-one-time-or-evergreen-child)).
- A group-ramped bundle with a One-Time or Evergreen child is refused even when the child is limited to segment 1.
- A plain early renewal of a ramp-stamped asset is refused; use Create a Ramp Schedule
  [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. An unstamped UI-built root bundle took a plain early
  renewal quote [Measured: 2026-11-29, 264, second fresh scratch] (see
  [bundle-children-lifecycle.md](bundle-children-lifecycle.md#renewal)).
