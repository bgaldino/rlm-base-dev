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

**Amounts come from the Initial Sale action, prorated.** Each added action gets `AssetAction.Amount` = quantity change x
the Initial Sale `Amount` per unit x the share of the term left after the event, as a real mid-term change does (a one-unit
Term Annual reduction with nine months left: -337.81 on a price of 450). The state periods it adds have `Amount` 0, and so
do the platform's own: Revenue Management doesn't use that field. Read the amounts back, since counting rows doesn't show a
wrong one: `SELECT AssetId, CategoryEnum, ActionDate, QuantityChange, Amount FROM AssetAction WHERE AssetId IN (<asset Ids>) ORDER BY
AssetId, ActionDate`. Only the Renewals rows are 0 (unless the asset was sold for 0). Example: 2 units sold for 900, an upsell of 2 at 27% of the term: 2 x 450 x
0.73 = 657.00; a downsell of 1 at 47%: -238.50. Evergreen assets are skipped: their sale amount covers one period, not a term. [Measured: 2026-12-27, 264, default scratch build]

`DELTAS` are **absolute** unit changes (not a fraction of base qty) — tune them to
your qty.

`reset_augment.apex` deletes **only** records carrying augment's
provenance marker (`AssetActionSource.ExternalReference` /
`AssetStatePeriod.SegmentName` = `RLM_AUGMENT_LIFECYCLE`), never by the generic
`Type='Change'` — and is **preflighted**: an asset that gained real
renewal/amendment history *after* augment (surviving unmarked action/period count
≠ 1) is refused entirely, so the restore step can't overlap or clobber genuine
history.
