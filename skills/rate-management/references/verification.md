# Rate Management — Org Read-Back in Full

Read this with the read-back in [SKILL.md](../SKILL.md#org-read-back) when a count or a compared rate does not come out as
expected, after a partial load or a rerun, or when a refreshed table's status is unclear. Moved from there unchanged.

- **Rate cards, entries, tiers and price book mapping (Setup, or the `qb-rates` load):** synchronous. Count
  with `sf data query -q "SELECT COUNT() FROM RateCardEntry" --target-org <sf_alias_or_username>` (same for
  `RateAdjustmentByTier`, `RateCard`, `PriceBookRateCard`) and record the count before the write. The
  `qb-rates` plan upserts (existing `RateCardEntry` rows are skipped, then updated by pass 2; see below), so a key
  the org already holds adds no row: each count must grow by exactly the
  plan keys (each object's `externalId` in the plan's `export.json`) the org lacked before the load. On an org with none of them that is the CSV rows in
  `datasets/sfdmu/qb/en-US/qb-rates` (126, 128, 3, 2 at the time of writing); after a partial load it is only
  the missing keys. A rerun must not change them (duplicates show as growth), and the key join below must
  find every CSV key exactly once. Then `SELECT Rate, Status, Product.StockKeepingUnit, UsageResource.Code, RateUnitOfMeasure.UnitCode, RateCard.Name FROM RateCardEntry` and
  `SELECT LowerBound, UpperBound, AdjustmentType, AdjustmentValue, Product.StockKeepingUnit, UsageResource.Code, RateUnitOfMeasure.UnitCode, RateCardEntry.RateCard.Name FROM RateAdjustmentByTier`.
  Join on the plan's full key (entry: SKU, rate card, usage resource, unit code; tier: those plus
  `LowerBound` and `UpperBound`) and compare `Rate`, bounds, type and value to the CSV.
  `Status` differs by design: the CSV holds Draft and
  `activate_rates` sets Active, so compare Status to Active after activation. Order both queries by the key and diff row by row (one rate card can hold many entries with different
  `Rate`). An existing Active entry keeps its org values, so a changed CSV rate does not show on it; the
  pass-2 `Update` does overwrite `Rate` on Draft entries. SOQL returns at most 50,000
  rows, so a count above that needs a split query.
- **Activation:** `SELECT COUNT() FROM RateCardEntry WHERE Status = 'Draft' AND Product.StockKeepingUnit IN (<the plan's SKUs>)`
  must be 0 after `activate_rates` (nonzero is a partial or failed activation). An org-wide count also
  includes unrelated Draft entries; use it only if it matches the Draft count recorded before the write.
- **Decision table refresh after a rate change:** asynchronous; the flow or `refresh_all_decision_tables` /
  `manage_decision_tables` triggers it, not the check. Wait (up to about 10 minutes) until each refreshed
  rating table passes the `DecisionTable` query in `decision-tables` -> **Org read-back**: later sync stamp
  after the refresh started, `RefreshStatus` `Completed`. `Failed` or `CompletedWithWarnings` with a stamp after the refresh started is
  a stop (report its `RefreshFailureReason`), and so is any table without both at the limit; with an older
  stamp, the status can be left over from an earlier refresh. Then
  `cci task run check_decision_table_freshness --org <cci_alias>` must list no rating table Stale; a table
  reading Not comparable has no verdict, so the stamp and `RefreshStatus` are its whole read-back. Fresh proves a
  refresh ran, not that the stored rate equals the intended one. Then simulate the rating procedure with a
  known quantity and compare with the hand-computed rate. A rating procedure clone or activation made in
  Setup has no query here: unverified, human must read back (Setup, Expression Set status).
