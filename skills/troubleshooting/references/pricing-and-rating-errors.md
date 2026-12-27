# Decision Table, Expression Set and Rating Errors

Moved from `SKILL.md`; text unchanged except links and todo references. Pricing-runtime, activation and rating/rates failures (steps 2-3, 17, 33). Quick Rules, the step table and the diagnostic commands stay in [SKILL.md](../SKILL.md).

## Decision Table Errors

### Pricing is right in the data and wrong at runtime

**Cause:** A decision table is a materialised cache with no invalidation. A
refresh copies source rows in; nothing re-reads the source afterwards. So a
correct catalog, rate or contracted price that never reached a table reads as a
pricing bug — a tier that does not apply, a new SKU priced as if it did not
exist.

**Fix:** Check freshness before debugging anything else. A Stale verdict naming
the object you just edited is the answer.
```bash
cci task run check_decision_table_freshness --org beta
```
Runs `scripts/apex/checkDecisionTableFreshness.apex` and reports every table with
a verdict and a reason. Read-only. Add `-o param1 strict` to fail a build on any
stale table — only where no data load follows the refresh. To list every table
that reads a given object, use `-o param1 json`
(`skills/decision-tables/references/examples-and-platform-facts.md`).

⚠ **"Not comparable" is not a failure.** It means the check declined to guess.
Only **Stale** is a positive finding. Verdicts are scoped to the running user's
visible rows, so run it as an operator with org-wide read. Run as a user whom sharing can
hide rows from, it reports those tables Not comparable rather than Fresh.

Full detail — what each verdict means, the timing rule for automatic refreshes,
and why a lookup goes stale without its own row changing:
[Decision Tables](../../decision-tables/SKILL.md).

### Refresh timeout

**Cause:** Decision table refresh can be slow, especially for large tables
with many entries.

**Fix:** Retry. If persistent, try refreshing tables individually:
```bash
cci task run manage_decision_tables -o operation refresh -o developer_names "Table_Name" --org beta
```

### Active decision tables block deploy

**Cause:** Metadata API can't apply a *structural* change to an active decision
table ("Can't edit an active Decision Table"). Unchanged and non-structural
redeploys succeed.

**Fix:** The flow handles this with `deactivate_changed_decision_tables` (before
`deploy_pre`) and `deactivate_changed_post_prm_pricing_decision_tables` (before the
PRM table deploy): each check-only deploys the repo's active tables, deactivates
only those the platform rejects, and deploys them at once, which reactivates them. If
that deploy fails it tries to reactivate them and fails the step; a table it could not
reactivate is logged as an error with the `manage_decision_tables` activate command. It deactivates
nothing while the check-only deploy reports any other failure — read its warnings and
fix those first. To deactivate by hand:
```bash
cci task run manage_decision_tables -o operation deactivate -o developer_names "Table_Name" --org beta
```

---

## Expression Set Errors

### Row lock during activation/deactivation

**Symptom:** `UNABLE_TO_LOCK_ROW` error.

**Cause:** Concurrent access to expression set version records.

**Fix:** Automatic — both the CCI tasks and the `skills/expression-sets/scripts/` toolkit
retry their field-set PATCHes (`IsActive`, `ResourceInitializationType`) up to 4
attempts, waiting 2, 4 and 6 seconds, whenever the error mentions
`UNABLE_TO_LOCK_ROW`. If it still fails, wait and retry manually.

### Expression set activated without Rank

**Symptom:** An Active expression set version with no Rank. The sObject and Connect
surfaces refuse to activate a version without a Rank ("Enter a valid rank to enable ..."); a
Metadata deploy of an Active version with no `<rank>` is the one route measured that creates one
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].

**Fix:** An sObject update of `IsActive` to false deactivates it, and `Rank` can be
set on the inactive version; then reactivate with the Rank. Wait for: none; each
update is synchronous. Read back
`SELECT ApiName, VersionNumber, IsActive, Rank FROM ExpressionSetVersion WHERE ExpressionSetId = '<9QL>'`
and expect the version active at the unique Rank you set. `scripts/apex/updateExpressionSetVersions.apex`
covers only an inactive version 1 with a null Rank: it sets Rank 1 and activates it, and it does not touch
an active null-Rank version or any other version number. It runs one all-or-none `update` inside a
try/catch that only calls `System.debug`, so when another enabled version holds Rank 1 the "rank already
in use" error appears only in the debug log, the anonymous run still reports success, and the one conflict
rolls back every set in the batch. The `ExpressionSetVersion` Rank and `IsActive` read-back above is the
only real check; do not take the run's success as one. For an active null-Rank version, or a version other than 1, do the manual steps above with a unique Rank. An active version
refuses every edit except setting `IsActive` false ("An enabled Expression Set Version cannot be updated/deleted."),
so edit Rank only after deactivating. Full account:
[`../../expression-sets/references/multi-version-orgs.md`](../../expression-sets/references/multi-version-orgs.md).

### Place refuses every quote: "We couldn't find the default pricing procedure."

**Seen once:** after a `configure_revenue_settings` run failed (`ElementClickInterceptedException`, a spinner over the combobox), Place refused every quote with this message; a rerun of the task fixed it [Measured: 2026-11-29, 264, fresh scratch; one observation].
**Fix:** first [check for an org default promotions library](../../promotions/references/promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings): with one set, saving this repo's default pricing procedure was refused and left the org with none [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]. If none is set, rerun the task, and confirm quotes place before testing anything else ([`../../pricing-procedures/references/elements/price-propagation.md`](../../pricing-procedures/references/elements/price-propagation.md)).

### Prices look plausible, but a procedure change did not take effect

**Symptom:** quotes price without error and the numbers look reasonable, but a
step you know is in the procedure (a new formula, a constant control such as
`777`) does not land.

**Cause:** check `ProcedurePlanDefinitionVersion.IsActive` **first**. An inactive
procedure plan is skipped: pricing falls back to the Revenue Settings default
procedure and none of the plan's other procedures run. Inactive is the build
default (`procedureplans_active: false`), so this is only a fault when the
change you expect lives in a procedure only the plan runs (for example
`RLM_PRM_DISTI_Pricing_Procedure`). Measured on 264, a
discounted quote line still priced correctly with the plan off, but produced 3
`PricingProcessExecution` rows instead of 9. A failed expression-set import
used to leave the plan in this state (todo 170). By contrast, an active plan
whose expression-set version is inactive fails loudly: "Ensure that this
procedure has at least one active version."

**Fix:** first read the failure's health report. If it says the
expression-set version is **not confirmed inactive** after a failed PATCH, its
state is not confirmed: it was read back as still active, or could not be read at
all (whether a failed PATCH can leave it half-written or active was not traced) [Repo]. Inspect it and deactivate it before
touching the plan, because an active plan would route pricing to it [inferred]. Then query the plan
(`SELECT Id, IsActive FROM ProcedurePlanDefinitionVersion`). If the change belongs
to `RLM_DefaultPricingProcedure`, leave the plan inactive: the plan is not the cause,
so check that procedure's active version and the Revenue Settings default procedure.
Activate the plan only when you need a plan-only procedure, and accept the trade-off in
`datasets/sfdmu/procedure-plans/README.md` → *Activation* (price revision applied
twice, waterfall shows only the last procedure): `sf data update record --target-org <sf_alias_or_username>
--sobject ProcedurePlanDefinitionVersion --record-id <1Cv...> --values "IsActive=true"`. Re-check with a constant
control. Do not conclude "pricing works" from a plausible number.

---

## Rating & Rates Errors

### PUR activation fails: "effective period overlaps"

**Cause:** Duplicate Draft PURs exist (copies made by hand, or a load from an older plan
revision; the qb and q3 rating plans match existing PURs).

**Fix:**
1. Delete rating data: `cci task run delete_qb_rating_data --org beta` (manual teardown;
   `prepare_rating` no longer runs it). It is org-wide, so it deletes q3's rating data too
2. Re-load: `cci flow run prepare_rating --org beta`, with `q3` on if the org holds the q3
   data (or run `insert_qb_rating_data`, `insert_qb_rating_entitlements_data`, for a q3 org
   also `insert_q3_rating_data` and `insert_q3_rating_entitlements_data`, then
   `insert_qb_rates_data`, `activate_rating_records` and `activate_rates`)

`delete_qb_rating_data` does not need rates deleted first and leaves rate records in place (measured on 264, 2026-11-24).

### PUR deactivation ordering

**Cause:** Platform requires PURs to be deactivated in a specific order —
can't deactivate a PUR when related PURs on the same Product are still Active.

**Fix:** The `deleteQbRatingData.apex` script handles this with iterative
`Database.update(records, false)` (partial success) in a loop until all
are deactivated. If it hangs, check for PURs with unexpected relationships.

### Rate card entry deletion blocked

**Cause:** Can't delete rate adjustment records when related rate card entries
are inactive.

**Fix:** `deleteQbRatesData.apex` deletes in correct dependency order:
RateAdjustmentByTier → RateCardEntry → PriceBookRateCard → RateCard.

