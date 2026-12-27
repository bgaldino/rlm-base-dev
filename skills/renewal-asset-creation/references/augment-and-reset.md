# Augment and Reset: What Each Script Touches

Sub-file of [SKILL.md](../SKILL.md). Full detail for Quick Rule 5. Read it before you change either Apex script, when
`augment_asset_lifecycle.apex` skips an asset, and when `reset_augment.apex` refuses one.

**Augment is additive, pristine-only, and read-your-work.**
`augment_asset_lifecycle.apex` layers events onto EXISTING assets, reusing each
asset's real PBE/PSM/`PeriodBoundary` and its **booked, post-discount** per-unit
MRR from the Initial-Sale *state period* (never the list `UnitPrice`,
which is both pre-discount and per-term — so a discounted asset is not repriced
to list). It **only** touches *pristine* assets — exactly one Initial-Sale action
and one state period; any asset that already carries lifecycle history is skipped
(logged), never modified. A second run is a **no-op** — the pristine guard skips
an already-augmented asset rather than layering a duplicate series, so
`reset_augment.apex` first to rebuild. Smoke on one `ASSET_IDS`, verify, then scale
by `ACCOUNT_NAME_LIKE`.

**The `Amount` it writes is 0.** The script takes its per-unit amount from the Initial Sale state period, and the
platform leaves that period's `Amount` at 0. So every action, source and period it adds has amount 0, the upsell and
downsell included, while `QuantityChange`, `Quantity`, `Mrr` and `MrrChange` are right. A real change carries an amount:
a one-unit Term Annual reduction with nine months left had an action `Amount` of -337.81 on a price of 450. Don't show
`AssetAction.Amount` from augmented assets. [Measured: 2026-12-27, 264, default scratch build]

`DELTAS` are **absolute** unit changes (not a fraction of base qty) — tune them to
your qty.

`reset_augment.apex` deletes **only** records carrying augment's
provenance marker (`AssetActionSource.ExternalReference` /
`AssetStatePeriod.SegmentName` = `RLM_AUGMENT_LIFECYCLE`), never by the generic
`Type='Change'` — and is **preflighted**: an asset that gained real
renewal/amendment history *after* augment (surviving unmarked action/period count
≠ 1) is refused entirely, so the restore step can't overlap or clobber genuine
history.
