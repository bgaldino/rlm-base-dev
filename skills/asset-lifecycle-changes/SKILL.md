---
name: asset-lifecycle-changes
description: >-
  Model and verify what happens to sold assets in Revenue Cloud: amendments
  (add or remove quantity, co-termed), swaps, cancellations, renewals and
  rollbacks, and how a source's change policy (co-terming, re-banding, credits,
  renewal uplift) maps onto them. Covers where prices and attributes land on
  amendment, cancellation and renewal lines, bundle-component limits, credits by
  selling model, and a headless test that follows a change through reprice,
  order, activation and the asset. Use before promising lifecycle numbers in a
  demo or plan. Backdated changes and billing: rlm-business-apis →
  backdated-asset-lifecycle.md. Renewal test data: renewal-asset-creation.
metadata:
  area: transactions
  title: "Asset Lifecycle Changes"
  router: "Model and verify **amend, swap, cancel and renew** on sold assets: change policies, where prices and attributes land, credits, end-to-end tests"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Asset Lifecycle Changes — Amend, Swap, Cancel, Renew

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when a model has to survive after the sale: a customer adds locations,
moves to a cheaper plan, cancels an add-on or renews at a new price. The domain
skills cover the individual APIs. This one covers the modeling decisions and the
behaviour you have to verify, because Help describes how to set lifecycle changes up but
not the numbers they produce. Claims are tagged `[Help: <article>]`, `[Dev guide: <article>]`,
`[Repo: <path>]` and `[Measured: <date>, 264]`. `[Platform behaviour, traced]` is a rule
read from the platform's own behaviour, not measured here; where it explains a measured
claim, both tags appear. `[Platform behaviour, traced in part]` is the same, but only the
mechanism was read; its scope, path or consequence isn't established. The 2026-11-05 runs were on QuantumBit
builds. The 2026-11-11 runs were on fresh 264 `ent-sb0` scratch orgs, on a bundle sized by
CML root answers, priced by a procedure cloned from the shipped default with overlays,
with configuration rules on ([verification.md](references/verification.md) → Measured
results, 2026-11-11). The 2026-11-17 runs replayed a dated sequence of amendments and a
renewal on one bundle contract, on a fresh 264 `ent-sb0` scratch org with the repo's
node-status rule and trigger ([verification.md](references/verification.md) → Measured results,
2026-11-17).

## Quick Rules

1. **Decide each change type's numbers before you build, then test them past the first
   placement.** Follow the change from quote → reprice → order → reprice → activation →
   asset state periods → asset actions. A value that is right on the quote can still drift later
   ([verification.md](references/verification.md)).
    - **Never reprice a renewal or cancellation quote after its order is activated; treat other amendment shapes and
      ramped quotes the same until measured.** Pricing of a renewal, amendment
      or cancellation line reads the source asset's current state and activation changes it [Platform behaviour,
      traced in part]. A full reprice (`Force`, configuration `Skip`) after activation set a renewal's lines and total
      to 0 [Measured: 2026-11-12, 264, scratch, one org] and an activated cancellation's line and total to 0
      [Measured: 2026-11-26, 264, ent-sb0 harness build] (see [cancel-swap-and-linking.md](references/cancel-swap-and-linking.md)); an
      amend-add and an Evergreen-reduce amendment quote did not change [Measured: 2026-11-26, 264, ent-sb0 harness
      build]. Other amendment shapes, and any ramped quote, are not measured: keep the caution there. Why the reprice
      returned 0 is not traced. Read quote values before activation. A renewal quote that wasn't repriced still read its total after its order
      activated [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org].
2. **Read attributes as well as prices.** A quantity change on an amendment line placed with rules on can reset the
   line's attributes and, when a root answer changes, every answer the request didn't change goes back to its CML
   default. The cause appears to be a **missing configurator node status** on the source asset's action-source rows
   [Open: inferred from a blank-and-repeat test, not traced]; the repo's context rule and trigger fill it, and with both, answers held through repeated amendments and a renewal
   [Measured: 2026-11-11 and 2026-11-17, 264, fresh `ent-sb0` scratch orgs]. The 2026-11-05 reset did **not**
   reproduce on a current build with node status present [Measured: 2026-11-26, 264, ent-sb0 harness build]. After every
   activation in a multi-step replay, read the root's latest asset action source rows. Add quantity with
   `initiateAmendment` and `quantityChange`. Detail: [amendments-and-attributes.md](references/amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices).
3. **Amend, renew and cancel act on top-level assets.** Help says to select a bundle's parent asset
   [Help: `ind.qocal_amend_assets`, `ind.qocal_renew_assets`, `ind.qocal_cancel_assets`]; cancelling or renewing a
   component alone, and swapping a component asset, are refused [Measured: 2026-11-05 and 2026-11-26, 264]. To remove a
   Term Defined component, amend the root with `quantityChange` 0 and set the component line to -n (Place, rules on);
   to end an optional Term Defined component's asset, cancel its line inside that root amendment.
   `quantityChange` adds to the asset's own quantity, so "add 5 locations" on a root-attribute-sized bundle is a
   Place answer change that re-derives the children. A component price change prices only with configuration `Force`.
   Detail: [amendments-and-attributes.md](references/amendments-and-attributes.md#rule-3-amend-renew-and-cancel-act-on-top-level-assets).
4. **Know where the price lands.** On a renewal, cancellation or negative amendment the unit price moves to
   `QuoteLineDetail` / `OrderItemDetail` rows and the parent `UnitPrice` is null; a positive API amendment keeps it on
   the parent, a positive UI amendment moves it. A reduction draws from earlier lots last in, first out; a renewal
   prices each lot on its own row. Read detail rows (or `GrandTotal`), not a line-level roll-up. An amendment
   quote keeps the asset's price book [Help: ind.qocal_asset_lifecycle_considerations]. On the one asset measured, a price book entry change moved the amendment
   line's list price but not its unit or net price [Measured: 2026-11-26, 264 scratch org]; the asset's
   `PricingSource` decides which price a line takes ([change-policy-mapping.md](references/change-policy-mapping.md)). Detail:
   [prices-renewals-credits.md](references/prices-renewals-credits.md).
5. **One-time lines have no term to renew; Term Defined bundles renew in place** (same assets extended, "Change /
   Renewals"); evergreen components come back as No Change at quantity 0, and uplift them with a price amendment dated
   on the renewal start. Detail: [prices-renewals-credits.md](references/prices-renewals-credits.md#rule-5-one-time-lines-have-no-term-to-renew-term-defined-bundles-renew-in-place).
6. **On the quote, credits follow the selling model.** One-time: the full price. Evergreen: one period on the quote,
   but the **invoice** credits by day (a 2,000 per month line reduced by one unit: -1,000 invoiced against a -2,000 quote credit). Term Defined: quantity x net unit price
   x remaining periods **counted from the asset start** (a Term Defined cancel measured -10,510.03, not the
   calendar-year -10,518.95). State the quote and invoice values separately
   [Measured: 2026-11-26, 264, ent-sb0 harness build] (see [cancel-swap-and-linking.md](references/cancel-swap-and-linking.md)).
7. **Constraints apply to amendments too.** Test each change sequence with rules on and assert each refusal's
   message. A rule can remove a line silently (a requirement the solver satisfies with count 0), a swap can add a
   required line dated today, and a Force edit can flip untouched lines to Amend: read every line's delta, date and
   `QuoteAction.Type`. Detail: [amendments-and-attributes.md](references/amendments-and-attributes.md#rule-7-constraints-apply-to-amendments-too).
8. **Ramped bundles have their own limits:** amending an API-built group-ramped bundle with a one-time or evergreen
   child failed in the measured shapes [Repo: `ramped-quotes/references/bundle-children-lifecycle.md` → Amend and cancel limitation].
9. **Amending or cancelling assets whose order is still fulfilling may be limited by in-flight fulfillment.** A plain
   amendment was accepted with the Point of No Return flag copied to the step [Measured: 2026-11-13, 264, scratch,
   one org]; whether the state was in effect, and so enforcement, was not tested. A "no change after step X" rule needs its own validation `[inferred]`; see
   [dro-plans → updates-and-runtime.md](../dro-plans/references/updates-and-runtime.md).

## DO NOT

- **DO NOT** demo an inline quantity edit on an amendment of a configured product without first checking the build:
  the 2026-11-05 runs reset the attributes [Measured: 2026-11-05, 264, QuantumBit build], and a current build with node
  status present kept them [Measured: 2026-11-26, 264, ent-sb0 harness build]. Change quantity with `initiateAmendment`
  and `quantityChange` (Quick Rule 2).
- **DO NOT** order an amendment that changed a CML answer before reading every line's delta:
  the answers it didn't change can reset to their defaults (Quick Rule 2).
- **DO NOT** promise a source's cancellation-credit or re-banding rule from the docs alone.
  Measure it on the selling models the model uses (Quick Rule 6, [verification.md](references/verification.md)).
- **DO NOT** trust `UnitPrice` or `NetUnitPrice` on renewal, cancellation or negative
  amendment lines, or on a positive amendment edited in the UI (Quick Rule 4).
- **DO NOT** roll back a backdated change; it is refused once the amendment period has
  started [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`].
- **DO NOT** reprice a renewal or cancellation after its order is activated; treat other amendment shapes and ramped
  quotes the same until measured (Quick Rule 1).
- **DO NOT** quote an evergreen credit from the quote alone: the invoice credits by day (Quick Rule 6).
- **DO NOT** state a Term Defined cancel credit from calendar years: it counts from the asset start (Quick Rule 6).

## Entry Conditions

| Situation | Use |
|---|---|
| Map a source's change policy (co-term, re-band, credits, renewal uplift) onto Revenue Cloud | This skill → [change-policy-mapping.md](references/change-policy-mapping.md) |
| Prove a change's numbers and attributes end to end | This skill → [verification.md](references/verification.md) |
| Cancellation, evergreen credit, swap, linking a renewal to an Opportunity or open quote | This skill → [cancel-swap-and-linking.md](references/cancel-swap-and-linking.md) |
| Amend or renew against a contract id, and the errors those calls return | This skill → [amend-contract-assets.md](references/amend-contract-assets.md) |
| Load a customer's existing subscriptions as assets | This skill → [asset-migration.md](references/asset-migration.md) |
| Whether quote line groups survive order, asset, amend and renew | This skill → [group-continuity.md](references/group-continuity.md) |
| Backdated changes, invoices and credit memos | `rlm-business-apis` → `backdated-asset-lifecycle.md` |
| API request shapes (amend, renew, cancel, transfer, swap, upgrade, downgrade, rollback) | `rlm-business-apis`, `docs/api/transaction-management-apis-reference.md` |
| Build many renewal-ready assets or lifecycle history for a demo | `renewal-asset-creation` |
| Ramped (group ramp) quotes and their bundles | `ramped-quotes` → `bundle-children-lifecycle.md` |
| Renewal price uplift (price revision policy, CPI) | `pricing-setup` → `price-revision-policies.md`; `pricing-procedures` → `references/elements/price-revision-compound-uplift.md` |
| What the line editor shows on amendment, renewal and cancellation lines | `transaction-line-editor` |


## Sub-files

- [change-policy-mapping.md](references/change-policy-mapping.md): read when a source states rules for
  adds, swaps, cancellations and renewals, or gives a dated sequence of changes. Each rule
  maps to a platform action and what to check.
- [verification.md](references/verification.md): read when testing a change. It has the end-to-end
  test, the queries, the measured results, and what's still open.
- [amendments-and-attributes.md](references/amendments-and-attributes.md): read before an amendment of a configured bundle: attribute and answer resets, bundle components, Force and Skip, constraint behaviour, linking a child's `AssetActionSource` row to its parent's (Quick Rules 2, 3, 7).
- [prices-renewals-credits.md](references/prices-renewals-credits.md): read when reading or promising prices on renewal, cancellation or reduction lines, or credits by selling model (Quick Rules 4, 5, 6); also the amend request's start date and price book, and why the price book can't change once the amendment quote has lines.
- [lifecycle-recipes.md](references/lifecycle-recipes.md): read for date formats and start rules, end-date and price amendments, billing schedules after a price change, period boundary on amend lines, auto-activation and future-dated guard flows, true cancel versus amend to 0, start date and time zone, scheduled increases, re-banding, rollback and no revive, pause, blocking renewal, merging duplicates, and one asset per unit.
- [cancel-swap-and-linking.md](references/cancel-swap-and-linking.md): read for Term Defined cancellation, what a cancelled group still bills, evergreen quote vs invoice credit, swaps (refusals, limits, pairing, bundle children), transfers, moving to evergreen, linking renewals and amendments to Opportunities, open quotes and contracts, and Managed Asset Viewer filters.
- [amend-contract-assets.md](references/amend-contract-assets.md): read before calling `initiateAmendment` or `initiateRenewal` with a contract id: string ids, `renewContractId`, the date window, and what each refusal means.
- [asset-migration.md](references/asset-migration.md): read when loading a customer's existing subscriptions as assets.
- [group-continuity.md](references/group-continuity.md): read when a promise depends on quote line groups surviving order, asset, amend and renew, and for the asset-to-group join and a capture pattern.

## Examples

**"Add 5 locations mid-term, co-termed."** If the suite's quantity counts locations, amend the
top-level suite asset with `initiateAmendment`, using `quantityChange: 5` and
`amendStartDate` set to the mid-term date. If locations are a root attribute that sizes the children,
amend with `quantityChange` 0 and set the locations answer with a Place request, rules on; the
children re-derive as delta lines (Quick Rule 3). Then reprice, create the order and
activate. Check:
- the prorated value against the source's; Term Defined lines count the partial period by
  days, so months remaining ÷ 12 matches only on an anniversary (Quick Rule 6);
- the asset's new state period;
- that every other answer and attribute is unchanged (Quick Rule 2).

[change-policy-mapping.md](references/change-policy-mapping.md) has the volume-band question this
raises.

Modeling patterns that depend on these behaviours (tier as attribute or products, a temporary price
with a booked revert, an early-termination fee): [commercial-patterns.md](../product-catalog-modeling/references/commercial-patterns.md).

**"Cancel the support add-on but keep the device."** If the add-on is a bundle component,
cancelling it from its own asset is refused, but an amendment of the bundle can do it two ways.
Cancelling an optional add-on there (uncheck it in the configurator) ends its asset. Setting its line
to −n leaves the asset at 0, still listed on later amendments. Both were measured on Term Defined
add-ons only, and both gave a credit (Quick Rule 3). An evergreen add-on's cancellation or removal to 0
is **Open** (a one-lot partial reduction is measured, Quick Rule 6), and cancelling a required add-on
wasn't tried. Decide in the plan whether such an add-on must be its own line.

**"Move some units of a component to another plan."** If support is a bundle component, an
amendment has to act on the top-level asset (Quick Rule 3). A plan held as a root answer
moves all of the component's units, not some, and a split was refused where the component
group allows one plan. A swap of the component asset is refused ("the asset is a bundle child") [Measured: 2026-11-26, 264, ent-sb0 harness build]; swap the top-level asset.
[change-policy-mapping.md](references/change-policy-mapping.md) lists the paths with what to check;
pick one in the plan and measure it.

**"The customer will renew fewer seats than they have; quote the amendment on the deal we already opened."**
A renewal proposes the asset's own quantity, and the standard Amend creates its own quote
with no choice of opportunity. The repo's opt-in `asset_lifecycle_actions` flag ships both as actions
([unpackaged/post_asset_lifecycle_actions/README.md](../../unpackaged/post_asset_lifecycle_actions/README.md)):
a Renewal Quantity on the asset that is applied to the renewal quote's Renew lines once it is priced
(it stays on the asset until cleared, so it applies again at the next renewal),
Amend Assets on an opportunity (Initiate Amendment with `amendOpportunityId`), and Add Filtered Assets on
a quote (Initiate Amendment with `amendRecordId`, listing only assets that can still be amended)
[Measured: 2026-11-30, 264, ent-sb0 scratch build]. On a build without the flag, use the same actions
the flows call.

**"Renew at each lot's current price plus N%, and raise support by N% too."** Put the price
revision policy and `UnitPriceUplift` on the new-sale Term Defined lines; lots added by
amendment inherit them. Renew the root with a start and an end date, so each lot renews at its own price
plus the uplift (Quick Rule 4). Evergreen support isn't uplifted by the renewal: after it
activates, amend the root dated on the renewal start and set the support lines' new
`UnitPrice` with configuration `Force` (Quick Rules 3 and 5). Report the renewal total from
`GrandTotal`, and a combined total by adding the support change yourself: no single record
holds both.

## Validation Checks

- For each change type the model promises, [verification.md](references/verification.md)'s test passes:
  price, quote total, order total, asset state period, asset action amount and category,
  and attributes.
- `python scripts/ai/analyze_agent_tooling.py check` passes after edits to this skill.

### Org read-back

- **Carrying quote line groups onto an amend quote** ([group-continuity.md](references/group-continuity.md)): Apex inserts `QuoteLineGroup` rows and sets `QuoteLineGroupId` on lines. Nothing asynchronous to wait for, but reprice before ordering, since direct line DML marks the quote Transaction Incomplete. Read back `SELECT Id, Name FROM QuoteLineGroup WHERE QuoteId = '<new quote>'` and `SELECT Id, QuoteLineGroupId, QuoteAction.SourceAssetId FROM QuoteLineItem WHERE QuoteId = '<new quote>'`; expect one group per captured name and every line in the group its asset's Initial Sale order line carried. The expected group for each line comes from a join through `AssetActionSource`, and the new group ids exist only after the write, so `verify_org_state.py`'s equality-filter form cannot state the expectation beforehand; this stays a query plus a written comparison.
- **A lifecycle change** (initiate, Place edits, `createOrdersFromQuote`, order activation; the steps
  in [verification.md](references/verification.md)). Wait for: the asset updates after activation (poll the order's `Status` until `Activated`, then until
  the change's `AssetAction` row appears and the change shows on the asset: an amendment adds an `AssetStatePeriod` from its
  date, a cancellation ends the periods at the cancel date (a ramped asset keeps only its first period;
  [backdated-asset-lifecycle.md](../rlm-business-apis/references/backdated-asset-lifecycle.md)), and a renewal moves
  `Asset.LifecycleEndDate`, so wait on that (a Term Defined asset also gets a new state period for the renewal term, [Quick Rule 5](references/prices-renewals-credits.md#rule-5-one-time-lines-have-no-term-to-renew-term-defined-bundles-renew-in-place)); give up after about 5 minutes and treat that as a failure), then the *Asset Action Source Entries V2*
  decision table to finish refreshing (up to about 10 minutes; [the wait rule](../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing))
  before the next change. Record the `AssetStatePeriod` and `AssetAction` counts for the asset (for a bundle, list the root and each component asset in the `IN (...)` below and compare per asset) first:
  `sf data query -q "SELECT AssetId, StartDate, EndDate, Quantity, Amount, Mrr FROM AssetStatePeriod WHERE AssetId IN ('<asset>') ORDER BY AssetId, StartDate" --target-org <sf_alias_or_username>`
  and the same command with `SELECT AssetId, Type, CategoryEnum, QuantityChange, Amount, ActionDate FROM AssetAction WHERE AssetId IN ('<asset>') ORDER BY AssetId, ActionDate`;
  for a renewal also record `SELECT Id, LifecycleEndDate FROM Asset WHERE Id IN ('<asset>')` and expect a later date: the
  date part of the `renewEndDate` passed to `initiateRenewal` (optional; sent as a datetime, together with `renewStartDate`), or without one the
  renewal order line's `OrderItem.EndDate`. Expect exactly the rows and end dates that operation changes (no missing, no duplicate), a new
  period's `Quantity` equal to the line's `EndQuantity` (on an amendment the line's `Quantity` is the delta, so +1 on
  quantity 1 gives a period of 2), its `Mrr` for the whole asset rather than the line delta, by the measured rule for
  that change in [verification.md](references/verification.md) (an add on a `LastTransaction` asset: the new total at the last price;
  with the re-band overlay: existing units at their old price plus added units at the new band), the action's `QuantityChange` equal to the line's `Quantity`, and its `Type`,
  `CategoryEnum` and `Amount` equal to the quote line's and order line's amounts (`QuoteLineItem`/`OrderItem` `TotalPrice`, and the change in `Quote.TotalPrice` and `Order.TotalAmount`; name the field you compare). Compare money, `Mrr` included, to within half a unit of the currency's precision per line, since prices and the monthly division round. Attributes: `AssetStatePeriodAttribute`
  against the quote's `QuoteLineItemAttribute` (compare numbers as numbers).
