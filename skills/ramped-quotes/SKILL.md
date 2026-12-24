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
  version: "2.1.0"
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
per-segment **price uplift**, **compound** included, right.

> **Pinned to Release 264 / API v68.0.** Field legality and the enums here are live-observed on a 264 org; re-verify
> on the target release. The compound-uplift *engine* (the pricing procedure's `PriceRevision` element) belongs to
> [price-revision-compound-uplift.md](../pricing-procedures/references/elements/price-revision-compound-uplift.md).

Two distinct ramp mechanisms exist — do not confuse them:

- **Group ramp** (this skill): one `QuoteLineGroup` per period. The group holds `RampUpliftType`, so uplift can compound;
  compound uplift requires it.
- **Line ramp** (`createRampDeal` on a single line): ungrouped segments (`QuoteLineGroupId=null`). It **cannot** compound,
  and `RLM_DefaultPricingProcedure` applies **no** `UnitPriceUplift` to it at all (measured 2026-10-28). Prefer group ramps.

The legacy `/commerce/` ramp deal is out of scope; routes and shapes:
[build-sequence.md](references/build-sequence.md#ramp-mechanisms-compared).

## Quick Rules

1. **A group ramp is a per-period segment structure, and its shape depends on the *Multiple Ramp Schedules Per
   Transaction* setting** (`enableGroupRampMultiSchedulePref`). **ON (this repo's default) ⇒ two levels:** a top-level `QuoteLineGroup` with `Type='RampScheduleGroup'` and one **segment subgroup
   per period** under it (`ParentQuoteLineGroupId` → the schedule group). **OFF ⇒ a single-level list** of period
   groups (`ParentQuoteLineGroupId` null). Confirm the graph and ids by read-back on the target org.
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
   (`EditGroup`, `DeleteSegment`, `ConvertToNonRampedGroup`) status alone is not the outcome check: fail the call on a top-level `errorCode`, a non-empty `errorResponse` or `isSuccess` false, and
   read the records back ([segment-editing-and-recipes.md](references/segment-editing-and-recipes.md)).
5. **Compound uplift is group + engine, not a line write.** Set the per-segment
   percentage in **`QuoteLineItem.UnitPriceUplift`** (writeable) and the mode in
   **`RampUpliftType`** (`Standard`|`Compound`) on the ramp **group**: with
   multi-schedule ON (repo default), the **top-level `RampScheduleGroup`** (it
   cascades to segment subgroups and lines); with it OFF, the single ramp segment
   group. The pricing procedure's `PriceRevision` element does the compounding
   ([Compound uplift](references/compound-uplift.md)).
6. **`RampIdentifier` is the cross-segment linkage — constant per product across
   all segments.** Group the read-back matrix on it, not `SegmentIdentifier` (unique
   per line). `ParentQuoteLineGroupId` is **not** a linkage key.
7. **Report from the priced quote — never re-price.** PST already computed net
   prices, subtotals, and totals; read them back.
8. **`org_config.username` for `sf` CLI; `access_token` for REST only** (per
   `AGENTS.md`).
9. **A group-ramped bundle added by API (`AddProducts` into ramped segments) with a one-time or evergreen child cannot be
   amended** (`PlaceSalesTransactionPersistException`) [Measured: 2026-11-05/06, 264, scratch, one org]; cancel failed too
   where tried. Built in the quote UI, a ramp-stamped bundle with a one-time child amended, and so did unstamped bundles
   where tried; a ramp-stamped one with an Evergreen child was not tried
   ([shapes and orgs](references/pitfalls.md#api-built-ramped-bundle-with-a-one-time-or-evergreen-child)).
10. **In a UI-built Compound group ramp, a segment's uplift applies to every ramp-stamped line in it, unrounded**
    (One-Time and Evergreen lines too, whose `TotalPrice` doesn't follow the uplifted net); `UnitPriceUplift` 0 on a line
    exempts it. **A partial line edit re-applies the uplift to untouched ramp lines** (net prices move, totals don't):
    finish every ramp edit with a whole-quote Force reprice and read net prices, not totals. If the source rounds, add a
    rounding step after the ramp uplift [Measured: 2026-11-11/13, 264, scratch orgs; not on a Standard ramp]. When a line
    needs the exemption: [pitfalls.md](references/pitfalls.md#which-lines-a-segments-uplift-reaches).

## DO NOT

- **DO NOT** write system-generated / read-only fields on the graph: on the line,
  `EndQuantity`, `NetUnitPrice`, `TotalPrice`; on the Quote, `GrandTotal`,
  `TotalPrice`, `CalculationStatus`, `QuoteNumber`. They are computed — the call
  fails if you set them.
- **DO NOT** set `RampIdentifier` or `SegmentIdentifier` on a line — the ramp
  actions stamp them ([field-legality.md](references/field-legality.md)).
- **DO NOT** write `RampUpliftType` on `QuoteLineItem`/`OrderItem` via Place — it
  is engine-owned there (rejected as not-writeable even when FLS shows editable). Set it on the ramp **group**
  (Quick Rule 5).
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
  [verification.md](../asset-lifecycle-changes/references/verification.md)).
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
| Get **compound** per-segment uplift right (the `PriceRevision` engine, `IsCompoundUpliftEnabled`, prerequisites) | [Compound uplift](references/compound-uplift.md), then the engine file linked above |
| Turn on **Advanced Detail Line Pricing** / sync context definitions (a compound prerequisite) | `skills/context-service/SKILL.md` |
| Resolve Account / Pricebook / Product2 / PricebookEntry ids | [Discovering ids](references/verify-and-discover.md#discovering-ids) |
| Build a non-ramp quote → order → asset | `scripts/build_quote_to_asset.py`; `skills/txn-data-harness/SKILL.md` |
| The v68 Connect endpoint catalog (place, clone, ramp-deal, amend/renew/cancel) | `docs/salesforce/264/dev-guide/index.md` (the `/connect/rev/...` routes); `docs/api/transaction-management-apis-reference.md` summarizes it (the dev guide wins) |
| The RLM object and field model | `skills/revenue-cloud-data-model/SKILL.md` |
| A null `RampIdentifier` / stale context definitions | `skills/context-service/SKILL.md`; other known causes: [pitfalls.md](references/pitfalls.md#null-rampidentifier) |
| Replace the admin flow behind Create Ramp Schedule, or edit a segment's uplift after creation | [custom-ramp-flow.md](references/custom-ramp-flow.md) |
| A reprice, clone or partial-PATCH result looks wrong | [pitfalls.md](references/pitfalls.md) |

## The proven build sequence

Payloads, the leap-year rule and the response checks: [build-sequence.md](references/build-sequence.md).

1. **`placeSalesTransaction` create:** Quote + period-1 group + one `QuoteLineItem` per product (`Product2Id` and
   `PricebookEntryId`, Quote `CurrencyIsoCode` = account currency). Check the body for `errorResponse`, not just a Quote id.
2. **`groupRampAction: "EditGroup"`:** `IsRamped=true`, `SegmentType=Yearly`, segment 1 exactly 365 days; each
   `referenceId` the record's own Id. In multi-schedule mode, after the clones,
   POST the `RampScheduleGroup` parent yourself, then reparent the segments to it by DML; EditGroup and clone don't.
3. **Clone** the last segment's group (Quick Rule 3), once per *additional* period (N−1).
4. **Place PATCH:** `RampUpliftType='Compound'` on the parent group and `UnitPriceUplift` per segment line, `pricingPref: "Force"`.

Poll between calls (Quick Rule 4) and read the groups back before the prices ([verify-and-discover.md](references/verify-and-discover.md)).

## Examples

**Worked example — a 3-year ramp on a standalone SKU.** Resolve ids for one term-defined product and its standard, active
`PricebookEntry` in the account currency, run the sequence above with two clones, then report TCV, per-year subtotal,
% of TCV and the ramp-by-product matrix ([each step](references/build-sequence.md#worked-example-step-by-step)).

Expected compound shape (base 360, uplifts 5/3%): 360 → 378 → 389.34 (applied % 0 → 5 → 8.15). The uplift isn't
rounded.

## Validation Checks

- [ ] Group ramp, not a line ramp, if compound uplift is in scope.
- [ ] The `Yearly` segment 1 sent to EditGroup is **exactly 365 days** and doesn't contain
      29 February; `Custom` used for variable/calendar durations.
- [ ] `BillingTreatmentId` resolved on each line whose frequency differs from the term
      unit (Active, account
      currency, `CanChangeBillingFrequency=true`).
- [ ] No read-only/system fields written on the graph ([`field-legality.md`](references/field-legality.md)).
- [ ] `RampUpliftType='Compound'` on the ramp **group** (Quick Rule 5), never on the line;
      per-segment `UnitPriceUplift` set on lines, then repriced with `pricingPref:"Force"`.
- [ ] `CalculationStatus` polled to a settled state between calls, and every in-org group action's response and records
      checked (Quick Rule 4); unknown status halted, not assumed.
- [ ] Group shape asserted before prices: segment fields set, one segment per period, and in
      multi-schedule mode one `RampScheduleGroup` parent that every segment points at.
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
  terminal value for the org (`CompletedWithTax` or `TaxCalculationSuccess` where tax runs; `CompletedWithPricing` where tax is off,
  `taxPref` is `Skip` or every line has a negative quantity: `Status` section of that file; any value
  containing `Failed`, `QuoteRequestPartiallySaved`, `PartialSaveSuccess` or an unlisted value is a stop); still unsettled
  after about 5 minutes is a failure. Then read the
  `QuoteLineGroup` and `QuoteLineItem` queries there. For Create, record
  `SELECT COUNT() FROM Quote WHERE OpportunityId = '<OppId>'` (or `AccountId`) before and after: one new quote, so a retry that made two shows. Compare against the request: segment count equals
  the periods (extra groups are duplicate clones), every segment has `IsRamped`, `SortOrder` and
  `SegmentType`, exactly one `RampScheduleGroup` parent in multi-schedule mode and each segment's
  `ParentQuoteLineGroupId` is its Id, `RampUpliftType` on the group equals the value sent (`Compound` or `Standard`), each segment-1 `RampIdentifier` has one line in every segment (lines = products x periods), and each line's
  `UnitPriceUplift` equals the value sent. Line prices equal the expected shape to within half a unit of the currency's
  precision (the engine's uplift is unrounded); sum `NetTotalPrice`, not `TotalPrice`, for TCV.
- **DeleteSegment:** `Quote.CalculationStatus` is not the check (Quick Rule 4). Before the call, capture the group Id and the Ids of its lines and write the expected-state file: one check per
  captured Id, each `count: 0`; never count ungrouped ramp-stamped lines by date window. After it, run `python scripts/verify_org_state.py --target-org <sf_alias_or_username>
  --expect <file>`; its exit code and receipt are the check; a line still there is an orphan (a group-alone
  delete leaves its lines, with `QuoteLineGroupId` null). Then query that schedule's surviving segments by `StartDate` and
  compare in writing: each `StartDate` is the previous `EndDate` plus one day.
- **ConvertToNonRampedGroup:** the same script, file written before the call, expecting `IsRamped` false and `SegmentType` null on the group, and null
  `RampIdentifier` and `SegmentIdentifier` on every line of it, with the line count. Files and queries for
  both: [group-action-read-back.md](references/group-action-read-back.md).
- **Order activation and amend, cancel or renew of a ramped quote:** a ramp that prices correctly can
  still fail here, so read the order and asset rows the follow-on skill names. If you cannot read them,
  say "unverified: human must read back".

## Sub-files

- `references/build-sequence.md` — the API build with payloads (create, EditGroup, clone, compound PATCH), ramp mechanisms compared, the worked example, a toolkit in development. Read it to build a group ramp.
- `references/verify-and-discover.md` — `CalculationStatus` polling, read-back queries and report, resolving ids. Read it between and after build calls.
- `references/pitfalls.md` — measured detail behind Quick Rules 9 and 10 and the DO NOT list. Read it when a result looks wrong.
- `references/compound-uplift.md` — quote-side prerequisites for Compound, a read-back check, the unrounded precision. Read it when applying or checking Compound.
- `references/field-legality.md` — which ramp and pricing line fields are writable on live 264, including `QuoteLineGroup.UnitPriceUplift`. Read it when a call rejects a field.
- `references/custom-ramp-flow.md` — the Create Ramp Schedule admin flow contract (no inputs on 264), editing a segment's uplift after creation, and ramping products automatically. Read it before customizing the ramp flow.
- `references/bundle-children-lifecycle.md` — a group-ramped bundle with a one-time or evergreen child: limiting the child to
  segment 1, what a UI-built bundle ramp carries, assetization shape, the amend/cancel 500 on API-built bundles, renewal
  rules, lifecycle prerequisites. Read it before amending, cancelling or renewing a ramped bundle.
- `references/segment-editing-and-recipes.md` — the six `groupRampAction` values, in-org clone, deleting or converting a segment, Browse Catalogs scope, delete limits, configure-then-clone, per-segment attributes, names and dates, trial segment, Flexible Start Dates, a segment-gated rule, early ramped renewal refusals. Read it when editing segments or adding products to a ramp in the UI.
- `references/group-action-read-back.md` — expected-state files and queries. Read it before a `DeleteSegment` or `ConvertToNonRampedGroup` call.
- `references/ui-group-ramp.md` — building a Standard or Compound group ramp in the 264 quote UI, expected
  prices and assets, how to verify. Read it for a UI demo or a UI-built quote.
