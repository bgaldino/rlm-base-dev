---
name: ramped-quotes
description: >-
  Build and verify multi-year Revenue Cloud group-ramp quotes through the Connect API
  or the quote UI. Use when creating per-period quote groups, cloning ramp segments, checking price
  uplift or compound uplift, or distinguishing group ramps from line ramps.
metadata:
  area: transactions
  title: "Ramped Quotes"
  router: "Build / verify a multi-year group **ramp** quote + per-segment (compound) uplift"
  version: "1.0.1"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Ramped Quotes — Build & Verify Multi-Year Group Ramps

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to build, verify, or report a **multi-year ramped** Revenue Cloud
quote (one commitment segment per period) over the Connect API or in the quote UI, and to get the
per-segment **price uplift** — including **compound** uplift — right. It is
consumable by any AI agent (Cursor, Claude Code, Copilot, Codex, Windsurf,
Aider).

> **Pinned to Release 264 / API v68.0.** Field legality (`references/field-legality.md`) and the enums here are
> live-observed on a 264 org (v68.0); re-verify on the target release at merge
> time. Ramp build is **transaction authoring**; the compound-uplift *engine*
> (the pricing procedure's `PriceRevision` element) belongs to
> `skills/pricing-procedures/references/elements/price-revision-compound-uplift.md` —
> this skill links to it, not duplicates it.

Two distinct ramp mechanisms exist — do not confuse them:

| Mechanism | Shape | Compounds? |
|---|---|---|
| **Group ramp** (this skill) — `placeSalesTransaction` create → `groupRampAction: EditGroup` → clone × (N−1) → add the `RampScheduleGroup` parent (multi-schedule) | one **`QuoteLineGroup`** per period; segments carry `RampIdentifier` | **Yes** — the group holds `RampUpliftType`, so uplift can compound |
| **Line ramp** — `createRampDeal` on a single line (`/connect/revenue-management/sales-transaction-contexts/{lineId}/actions/ramp-deal-create`) | ungrouped segments (`QuoteLineGroupId=null`) | **No**: there's no group to hold the uplift mode, and `RLM_DefaultPricingProcedure` applies **no** `UnitPriceUplift` to line ramps at all (the ramp filter is limited to group ramps; measured 2026-10-28). Prefer group ramps. |
| *(legacy)* `/commerce/sales-transactions/ramp-deals` (v63–66) | quantity/revenue **commitment** ramp on the deprecated `/commerce/` path | out of scope |

**Compound price uplift requires the group ramp.** Build it with the sequence below, or in the
quote UI (`references/ui-group-ramp.md`, measured on 264).

## Quick Rules

1. **A group ramp is a per-period segment structure — and its shape depends on the
   *Multiple Ramp Schedules Per Transaction* setting** (`enableGroupRampMultiSchedulePref`),
   which **this repo enables by default** (`config/project-scratch-def.json`,
   `unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml`). **ON (repo
   default) ⇒ a two-level structure:** a top-level `QuoteLineGroup` with
   `Type='RampScheduleGroup'` and one **segment subgroup per period** nested under it
   (`ParentQuoteLineGroupId` → the schedule group). **OFF ⇒ a single-level list** of
   period groups (`ParentQuoteLineGroupId` null). Either way the call order is: (1)
   `placeSalesTransaction` **create** — Quote + period-1 group + one `QuoteLineItem`
   per product; (2) `groupRampAction: "EditGroup"` — `IsRamped=true`,
   `SegmentType=Yearly`, which converts the posted group into segment 1 and stamps
   `RampIdentifier` on its lines; (3) **clone × (N−1)** — one clone per
   *additional* period; (4) in multi-schedule mode, add the `RampScheduleGroup` parent
   yourself (measured on 264: neither call creates it, see step 2). A 3-year ramp =
   create + EditGroup + 2 clones + parent. The exact
   two-level graph and resulting ids must be confirmed by read-back on the target org
   (live-verify rule below).
2. **The group is created plain, then ramped by `EditGroup`.** Do **not** try to
   `POST` an already-ramped group. `EditGroup` sets `IsRamped`/`SegmentType`/dates.
3. **Clone is a separate Connect resource**, not a `groupRampAction`:
   `POST /connect/rev/sales-transaction/actions/clone` with
   `{salesTransactionId, recordIds:[<last ramped group id>] (max 1), options:{lineScope}}`.
   `lineScope` ∈ `AllLines` (default) | `RampedLinesOnly`. **Clone only the last
   segment's group.**
4. **Between mutating calls, poll `Quote.CalculationStatus` to a settled state**
   before the next call. Treat an unrecognized status as *stop and look*, never
   "assume done" (see [Status](references/verify-and-discover.md#status)). For the in-org group actions
   (`EditGroup`, `DeleteSegment`, `ConvertToNonRampedGroup`) status alone is not the outcome check (a refusal left `GroupRampConfigurationFailed` in every measured case, but an accepted call may already read settled): fail the call on a top-level `errorCode`, a non-empty `errorResponse` or `isSuccess` false, and use the record read-back as the outcome check
   (see [segment-editing-and-recipes.md](references/segment-editing-and-recipes.md)).
5. **Compound uplift is group + engine, not a line write.** Set the per-segment
   percentage in **`QuoteLineItem.UnitPriceUplift`** (writeable). Set the mode in
   **`RampUpliftType`** (`Standard`|`Compound`) on the ramp **group** — with
   multi-schedule ON (repo default), on the **top-level `RampScheduleGroup`** (it
   cascades to segment subgroups and lines); with it OFF, on the single ramp segment
   group. `RampUpliftType` is engine-owned on the *line* and rejected there. The
   compounding itself is driven by the pricing procedure's `PriceRevision` element;
   see [Compound uplift](references/compound-uplift.md).
6. **`RampIdentifier` is the cross-segment linkage — constant per product across
   all segments.** Group the read-back matrix on it, not `SegmentIdentifier` (unique
   per line). `ParentQuoteLineGroupId` is **not** a linkage key: with multi-schedule
   ON a segment subgroup's `ParentQuoteLineGroupId` points to its top-level
   `RampScheduleGroup`; only with it OFF is it null.
7. **Report from the priced quote — never re-price.** PST already computed net
   prices, subtotals, and totals; read them back.
8. **`org_config.username` for `sf` CLI; `access_token` for REST only** (per
   `AGENTS.md`).
9. **A group-ramped bundle added by API (`AddProducts` into ramped segments) with a one-time or evergreen child cannot be
   amended** (`PlaceSalesTransactionPersistException`) [Measured: 2026-11-05/06, 264, scratch, one org]; cancel failed too where tried. Built in the quote UI and ramp-stamped, the
   one-time shape amended [Measured: 2026-11-05/06, 264, scratch, one org]. Amending a ramp-stamped UI-built bundle with an Evergreen child
   was not tried [Open: amend the 2026-11-11 shape]. On the first 2026-11-29 org, quote UI-built bundles that stayed unstamped (One-Time, Evergreen,
   nested and Term roots, Evergreen children included) amended and cancelled per segment [Measured: 2026-11-29, 264,
   fresh scratch]; the second org's Term-root shapes were not ordered, and its One-Time and Evergreen roots were ordered and activated, then only taken through early renewal (ramped refused; a plain early-renewal quote created, not ordered; not amended or cancelled) [Measured: 2026-11-29, 264, second fresh scratch]
   ([`../product-catalog-modeling/references/selling-models-and-lifecycle.md`](../product-catalog-modeling/references/selling-models-and-lifecycle.md#selling-model-of-the-bundle-root); stamping: [ui-group-ramp.md step 4](references/ui-group-ramp.md#steps)). Detail and the assetization shapes:
   [bundle-children-lifecycle.md](references/bundle-children-lifecycle.md#amend-and-cancel-limitation). Tags dated 2026-11-29: "fresh scratch" is the org of the first group-ramp runs; "second fresh scratch" is a later fresh default build the same day.
10. **In a UI-built Compound group ramp, a segment's uplift applies to every ramp-stamped line in it, unrounded**
    (One-Time and Evergreen lines too, whose `TotalPrice` doesn't follow the uplifted net; `UnitPriceUplift` 0 on a line
    exempts it). **A partial line edit re-applies the uplift to untouched ramp lines** (net prices move, totals don't):
    finish every ramp edit with a whole-quote Force reprice and read net prices, not totals. No line needs the exemption
    when the source's one-time and evergreen items sit outside the segments (top-level, unramped lines took no uplift)
    or when every ramped line should take the uplift [Open: measure a mixed ramp where only some ramped lines should take the uplift]. A line without a `RampIdentifier` took no uplift (a
    standalone Evergreen product, one org). The uplifted price keeps full precision, not cents: add a rounding step
    after the ramp uplift if the source rounds. [Open: not measured on a Standard ramp; measure one with several products and a rounded price. The 2026-10-29
    Standard UI run had one Term product and exact prices]
    [Measured: 2026-11-11/13, 264, scratch orgs] (detail in [pitfalls.md](references/pitfalls.md#partial-line-patch-on-a-compound-ramp),
    [ui-group-ramp.md](references/ui-group-ramp.md#what-the-segment-uplift-reaches), [compound-uplift.md](references/compound-uplift.md)).

## DO NOT

- **DO NOT** write system-generated / read-only fields on the graph: on the line,
  `EndQuantity`, `NetUnitPrice`, `TotalPrice`; on the Quote, `GrandTotal`,
  `TotalPrice`, `CalculationStatus`, `QuoteNumber`. They are computed — the call
  fails if you set them.
- **DO NOT** set `RampIdentifier` or `SegmentIdentifier` on a line — the ramp
  actions stamp them. [Open: whether a caller write is refused is not measured] ([field-legality.md](references/field-legality.md)).
- **DO NOT** write `RampUpliftType` on `QuoteLineItem`/`OrderItem` via Place — it
  is engine-owned there (rejected as not-writeable even when FLS shows editable). Set it on the ramp **group**: the
  **top-level `RampScheduleGroup`** in multi-schedule mode (repo default), or the single segment group when the
  setting is off; it cascades to every ramped line in the schedule.
- **DO NOT** use the trial segment type `Trial` — the live enum is **`FreeTrial`**
  (`SegmentType` ∈ `Yearly`, `Custom`, `FreeTrial`, `Prorated`).
- **DO NOT** clone more than one group per call (`recordIds` takes exactly one id, the last segment's group), or
  expect a clone to vary quantity or price per period: it copies the prior segment as-is, so set per-segment values
  (quantity, `UnitPriceUplift`) after cloning. Do not fake growth silently; note it.
- **DO NOT** rely on an active CML model to add **standalone** products to a ramp segment, or put a one-instance
  rule on a quote-level virtual container (it sees every segment's lines at once). A rule-added child of a ramped
  parent is ramped. Measured detail: [pitfalls.md](references/pitfalls.md#cml-rules-and-ramp-segments).
- **DO NOT** treat a null `RampIdentifier` on read-back as a graph mistake before checking stale context
  definitions (sync them), a line a group-level CML `require` added, an `AddProducts` bundle child, a
  standalone Evergreen line, or a quote UI-built bundle of an unstamped shape: [pitfalls.md](references/pitfalls.md#null-rampidentifier).
- **DO NOT** trust a `pricingPref: "System"` reprice to fix a **cloned** segment: delta pricing can skip its stale
  lines. Make the final reprice `Force` and check each ramp line's `PriceWaterfallIdentifier` starts with its own Id
  ([pitfalls.md](references/pitfalls.md#system-reprice-of-a-cloned-segment)).
- **DO NOT** trust untouched lines after a **partial line PATCH on a Compound ramp**
  ([pitfalls.md](references/pitfalls.md#partial-line-patch-on-a-compound-ramp)).
- **DO NOT** reprice a lifecycle quote after its order is activated: lifecycle lines price from the source asset's
  current state and activation rewrites it. A renewal and a cancellation repriced to 0; other amendment shapes and
  ramped quotes are unmeasured, so treat them the same ([pitfalls.md](references/pitfalls.md#reprice-after-activation),
  [asset-lifecycle-changes/references/verification.md](../asset-lifecycle-changes/references/verification.md)).
- **DO NOT** claim a build "works" from an offline dry-run — a mutating ramp run
  must be verified against a **live 264 org**, writing only to a confirmed
  **writable** org.
- **DO NOT** assume a custom Create Ramp Schedule flow receives the quote id: it receives no inputs on 264
  ([custom-ramp-flow.md](references/custom-ramp-flow.md)).

## Entry Conditions

| Situation | Use |
|---|---|
| Build / add a segment to / verify a multi-year **group** ramp quote | This skill |
| Build or check a group ramp **in the quote UI** (demo, rep-built quote) | `references/ui-group-ramp.md` |
| Get **compound** per-segment uplift right (the `PriceRevision` engine, `IsCompoundUpliftEnabled`, prerequisites) | [Compound uplift](references/compound-uplift.md) → `skills/pricing-procedures/references/elements/price-revision-compound-uplift.md` |
| Turn on **Advanced Detail Line Pricing** / sync context definitions (a compound prerequisite) | `skills/context-service/SKILL.md` |
| Resolve Account / Pricebook / Product2 / PricebookEntry ids | [Discovering ids](references/verify-and-discover.md#discovering-ids) |
| Build a non-ramp quote → order → asset | `scripts/build_quote_to_asset.py`; `skills/txn-data-harness/SKILL.md` |
| The v68 Connect endpoint catalog (place, clone, ramp-deal, amend/renew/cancel) | `docs/salesforce/264/dev-guide/index.md` (tracked 264 dev-guide index — use the `/connect/rev/...` payloads above). `docs/api/transaction-management-apis-reference.md` is a v68-grounded summary of the same routes; prefer the dev-guide page when the two disagree |
| A null `RampIdentifier` / stale context definitions | `skills/context-service/SKILL.md`; for a line a group-level CML `require` added, or a one-time/evergreen child added with `AddProducts`, see [bundle-children-lifecycle.md](references/bundle-children-lifecycle.md#amend-and-cancel-limitation) and Quick Rule 9; a standalone Evergreen line carries none ([ui-group-ramp.md](references/ui-group-ramp.md)), nor does a quote UI-built bundle of an unstamped shape ([ui-group-ramp.md step 4](references/ui-group-ramp.md#steps)) |
| Replace the admin flow behind Create Ramp Schedule, or edit a segment's uplift after creation | [custom-ramp-flow.md](references/custom-ramp-flow.md) |
| A reprice, clone or partial-PATCH result looks wrong | [pitfalls.md](references/pitfalls.md) |

## The proven build sequence

Full payloads, the leap-year rule, the multi-schedule parent and the response checks are in
[build-sequence.md](references/build-sequence.md). In order:

1. **`placeSalesTransaction` create:** Quote + period-1 group + one `QuoteLineItem` per product (`Product2Id` and
   `PricebookEntryId`, Quote `CurrencyIsoCode` = account currency). Check the body for `errorResponse`, not just a Quote id.
2. **`groupRampAction: "EditGroup"`:** `IsRamped=true`, `SegmentType=Yearly`, segment 1 exactly 365 days; each
   `referenceId` the record's own Id. In multi-schedule mode add the `RampScheduleGroup` parent yourself after the clones.
3. **`POST /connect/rev/sales-transaction/actions/clone`** once per additional period, cloning the last segment's group.
4. **Place PATCH:** `RampUpliftType='Compound'` on the parent group and `UnitPriceUplift` per segment line, `pricingPref: "Force"`.

Poll `Quote.CalculationStatus` between calls and read the groups back before the prices
([verify-and-discover.md](references/verify-and-discover.md)). Compound uplift: [compound-uplift.md](references/compound-uplift.md) and
[the engine](../pricing-procedures/references/elements/price-revision-compound-uplift.md).

## Examples

**Worked example — a 3-year ramp on a standalone SKU** (substitute your own ids):

1. Resolve ids for one eligible subscription (term-defined) product + its standard,
   active `PricebookEntry` in the account currency (no per-product ramp flag needed
   for group ramps).
2. `placeSalesTransaction` create → Quote + "Year 1" group + one line (365-day
   window; resolve a `BillingTreatmentId`). Poll until settled: `CompletedWithPricing`
   on a default Foundations build, `CompletedWithTax` where estimated tax is on.
3. `placeSalesTransaction` `EditGroup` on the Year-1 group (`IsRamped=true`,
   `SegmentType=Yearly`, each `referenceId` the record's Id). Poll.
4. `cloneSalesTransaction` twice (Year 2, Year 3), each cloning the last ramped
   segment. Poll after each. In multi-schedule mode, then POST the `RampScheduleGroup`
   and reparent the segments to it by DML (step 2 of the sequence), and read the groups
   back to get its id.
5. For compound uplift (step 4 of the sequence): PATCH `RampUpliftType='Compound'`
   on the **top-level `RampScheduleGroup`** and per-segment `UnitPriceUplift`, then
   reprice (`pricingPref:"Force"`) and poll (needs the fully-configured
   `PriceRevision` engine — [Compound uplift](references/compound-uplift.md)).
6. Read back; report TCV, per-year subtotal, % of TCV, ramp-by-product matrix.

Expected compound shape for this 3-year ramp (base 360, uplifts 5/3% — baseline +
2 uplifts = 3 periods): 360 → 378 → 389.34 (applied % 0 → 5 → 8.15). A 4-year ramp
would add a 3rd uplift, e.g. +2% → 397.1268 (applied % 10.313; the uplift isn't rounded, so 397.13
only with a rounding step after the ramp uplift, see `references/compound-uplift.md`).

## Validation Checks

- [ ] Group ramp (per-period segment structure — the two-level `RampScheduleGroup`
      in the repo's multi-schedule default), not a line ramp, if compound uplift is
      in scope.
- [ ] The `Yearly` segment 1 sent to EditGroup is **exactly 365 days** and doesn't contain
      29 February (clones end later segments on calendar anniversaries); `Custom` used for
      variable/calendar durations.
- [ ] `BillingTreatmentId` resolved on each line whose frequency differs from the term
      unit (Active, account
      currency, `CanChangeBillingFrequency=true`).
- [ ] No read-only/system fields written on the graph (see [`field-legality.md`](references/field-legality.md)).
- [ ] `RampUpliftType='Compound'` on the ramp **group** (the top-level
      `RampScheduleGroup` in multi-schedule mode), never on the line; per-segment
      `UnitPriceUplift` set on lines, then repriced with `pricingPref:"Force"`.
- [ ] `CalculationStatus` polled to a settled state between calls (for in-org group actions status alone is not the outcome check: fail on a top-level `errorCode`, a non-empty `errorResponse` or `isSuccess` false on every response, and read the records back); unknown status
      halted, not assumed.
- [ ] Group shape asserted before prices (*Read-back*): segment fields set, one segment per
      period, and in multi-schedule mode one `RampScheduleGroup` parent that every segment points
      at.
- [ ] Read-back grouped on `RampIdentifier`; every ramped line carries both
      `RampIdentifier` and `SegmentIdentifier` (proves it went through
      `groupRampAction`); TCV reconciles.
- [ ] Compound arithmetic verified against a read-back (applied % compounds on the
      prior factor).
- [ ] Any mutating run executed against a confirmed **writable** live 264 org.

### Org read-back

The queries are in [verify-and-discover.md](references/verify-and-discover.md) → Read-back; run them with
`--target-org <sf_alias_or_username>` after every build call, not only the last.

- **Create, EditGroup, clone, compound PATCH, reprice:** wait until `Quote.CalculationStatus` is a
  terminal value for the org (`CompletedWithPricing` where estimated tax is off, `taxPref` is `Skip` or every line has a negative quantity;
  `CompletedWithTax` where tax runs, which the describe may list as `TaxCalculationSuccess`; any value containing `Failed`, `QuoteRequestPartiallySaved`, `PartialSaveSuccess` or an unlisted value is a stop, `Status` section of that file); still unsettled after about
  5 minutes is a failure. Then read the
  `QuoteLineGroup` and `QuoteLineItem` queries there. For Create, record
  `SELECT COUNT() FROM Quote WHERE OpportunityId = '<OppId>'` (or `AccountId`) before and read it after: one
  new quote, so a retry that made two shows (the read by `QuoteId` alone cannot). Compare against the request: segment count equals
  the periods (extra groups are duplicate clones), every segment has `IsRamped`, `SortOrder` and
  `SegmentType`, exactly one `RampScheduleGroup` parent in multi-schedule mode and each segment's
  `ParentQuoteLineGroupId` is its Id, `RampUpliftType` on the group equals the value sent (`Compound` or `Standard`), each segment-1 `RampIdentifier` has one line in every segment (lines = products x periods), and each line's
  `UnitPriceUplift` equals the value sent. Line prices equal the expected shape (for example 360, 378,
  389.34) to within half a unit of the currency's precision, since the expected values are rounded and the
  engine's uplift is not; sum `NetTotalPrice`, not `TotalPrice`, for TCV.
- **DeleteSegment:** before the call, capture the group Id and the Ids of its lines (`SELECT Id FROM QuoteLineItem WHERE QuoteLineGroupId = '<GroupId>'`). Do not count ungrouped ramp-stamped lines by date window: line-ramp lines are ungrouped and ramp-stamped by design, so on a quote that has them over the same dates they would read as orphans. Write the expected-state file before the call, one check per captured Id, each `count: 0` (a count-only check other than `count: 0` is refused as untrusted: name a field to check as well, as the Convert example below does) [Measured: 2026-12-19, 264, ent-r0 harness build, new quote]: `{"label": "skx-delete-segment", "checks": [{"sobject": "QuoteLineGroup", "match": {"Id": "<GroupId>"}, "count": 0}, {"sobject": "QuoteLineItem", "match": {"Id": "<LineId1>"}, "count": 0}, {"sobject": "QuoteLineItem", "match": {"Id": "<LineId2>"}, "count": 0}]}` (one `QuoteLineItem` check per captured line; substitute every placeholder before use). `Quote.CalculationStatus` is already terminal on the first read for an accepted call (a refused delete left `GroupRampConfigurationFailed`), so polling it is not the check. Run `python scripts/verify_org_state.py --target-org <sf_alias_or_username> --expect <file> --receipt-dir <dir outside the repo>` (without `--receipt-dir` the receipt lands in the repo's `.readback/`); its exit code and the receipt in `--receipt-dir` are the check. A group-alone delete leaves its lines in the org with `QuoteLineGroupId` null, so a line check that fails is an orphaned line. Then `SELECT Name, StartDate, EndDate FROM QuoteLineGroup WHERE QuoteId = '<QuoteId>' AND IsRamped = true ORDER BY StartDate` (add `AND ParentQuoteLineGroupId = '<RampScheduleGroupId>'` for a multi-schedule quote, which has no schedule filter otherwise) is a query plus a written comparison: each `StartDate` is the previous `EndDate` plus one day (no gap).
- **ConvertToNonRampedGroup:** `Quote.CalculationStatus` is already terminal on the first read for an accepted call, so it is not the check. Both reads are equality checks on known values, so write the expected-state file before the call (substitute `<GroupId>` and the line count for the `count` placeholder before use) and run `python scripts/verify_org_state.py --target-org <sf_alias_or_username> --expect <file> --receipt-dir <dir outside the repo>`; its exit code and receipt are the check:
  `{"label": "skx-convert", "checks": [{"sobject": "QuoteLineGroup", "match": {"Id": "<GroupId>"}, "fields": {"IsRamped": false, "SegmentType": null}}, {"sobject": "QuoteLineItem", "match": {"QuoteLineGroupId": "<GroupId>"}, "count": <number of lines in the group>, "fields": {"RampIdentifier": null, "SegmentIdentifier": null}}]}`.
- **Order activation and amend, cancel or renew of a ramped quote:** a ramp that prices correctly can
  still fail here, so read the order and asset rows the follow-on skill names. If you cannot read them,
  say "unverified: human must read back".


## Sub-files

- `references/build-sequence.md` — the API build with payloads (create, EditGroup, clone, compound PATCH). Read it to build a group ramp.
- `references/verify-and-discover.md` — `CalculationStatus` polling, the read-back queries and report, and resolving Account, price book entry and billing treatment ids. Read it between and after build calls.
- `references/pitfalls.md` — measured detail behind the DO NOT list: CML rules in ramp segments, null `RampIdentifier`, reprice of a cloned segment, partial PATCH re-uplift, reprice after activation.
- `references/compound-uplift.md` — Compound price uplift: the quote-side prerequisites, a read-back
  check, and the unrounded precision (round after the uplift); the engine and full arithmetic live
  in `pricing-procedures`. Read it when applying or checking Compound.
- `references/field-legality.md` — which ramp and pricing line fields are writable on live 264, including `QuoteLineGroup.UnitPriceUplift`. Read it when a call rejects a field.
- `references/custom-ramp-flow.md` — the Create Ramp Schedule admin flow contract (no inputs on 264), editing a segment's uplift after creation, and ramping products automatically. Read it before customizing the ramp flow.
- `references/bundle-children-lifecycle.md` — a group-ramped bundle with a one-time or evergreen child: limiting the child to
  segment 1, what a UI-built bundle ramp carries per segment, assetization shape, the amend/cancel 500 on API-built bundles, renewal rules and lifecycle-recipe prerequisites. Read it before
  amending, cancelling or renewing a ramped bundle.
- `references/segment-editing-and-recipes.md` — the six `groupRampAction` values (EditGroup, DeleteSegment and ConvertToNonRampedGroup measured from in-org Apex; the rest traced), in-org clone, and the Place graph rules for DeleteSegment and ConvertToNonRampedGroup, Browse Catalogs order and scope from a segment row, gear and cart delete limits, configure-then-clone, per-segment attributes, segment names and date edits, trial segment, Flexible Start Dates, a segment-gated rule recipe, early ramped renewal refusals. Read it when editing segments or adding products to a ramp in the UI.
- `references/ui-group-ramp.md` — building a Standard or Compound group ramp in the 264 quote UI, the
  expected prices and assets, which lines the segment uplift reaches, and how to verify. Read it for
  a UI demo or a UI-built quote.

## Headless toolkit (in development)

A dependency-free `scripts/ramp_deals/` toolkit (schedule math, payload builders, status polling, read-back
invariants) mirroring `scripts/expression_sets/` is being built on branch `feat/ramp-deals-core`, not yet merged to
`main`. Until it lands, use the raw Connect calls in [build-sequence.md](references/build-sequence.md); when it merges, wire its
CLIs into this skill's routing.

## Related References

- **Compound-uplift engine** (`PriceRevision`, `IsCompoundUpliftEnabled`, ramp vs
  non-ramp path): [`../pricing-procedures/references/elements/price-revision-compound-uplift.md`](../pricing-procedures/references/elements/price-revision-compound-uplift.md).
- **Advanced Detail Line Pricing / context definition sync** (compound
  prerequisite; null-`RampIdentifier` fix): `skills/context-service/SKILL.md`.
- **v68 Connect endpoint catalog** (place, clone, ramp-deal, amend/renew/cancel):
  `docs/salesforce/264/dev-guide/index.md` (tracked 264 dev-guide — `/connect/rev/...`).
  `docs/api/transaction-management-apis-reference.md` summarizes the same v68
  routes; prefer the dev-guide page when the two disagree.
- **Non-ramp quote→order→asset builder:** `scripts/build_quote_to_asset.py`;
  `skills/txn-data-harness/SKILL.md`.
- **RLM object/field model:** `skills/revenue-cloud-data-model/SKILL.md`.

