---
name: renewal-asset-creation
description: >-
  Create assets due for renewal in set expiry windows, or give assets years of Renewal,
  Upsell and Downsell history. Use when preparing renewal test or demo data in Revenue
  Cloud; assets are built through Quote to Order to Activation. Bulk quotes, orders and
  invoices: txn-data-harness. What a real renewal does to prices:
  asset-lifecycle-changes.
metadata:
  area: transactions
  title: "Renewal Asset Creation"
  router: "Create renewal-ready assets across the 4 expiry windows + layer lifecycle event history"
  version: "2.0.0"
  writes_org: "true"
  destructive: "true"
  min_door: "workstation"
  full_doors: "build"
  org_needs: "billing-license"
---

# Renewal Asset Creation — expiry-bucket spread + lifecycle event history

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: the `sf` CLI or Python, and the repository files a step names (plugin or clone). To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Use this skill to produce renewal-ready Revenue Cloud **Assets** the realistic
way — Quote → Order → Activation, so every lifecycle field (`LifecycleEndDate`,
state periods) is platform-derived, never hand-inserted — spread across the four
renewal **expiry windows** (≤30 / 30-60 / 60-90 / >90 days), and optionally give
them a multi-year Renewal/Upsell/Downsell **event history** for renewal
revenue-insights and renewal-quote testing.

`<skill_dir>` is the absolute path of the folder that holds this file. The driver is in `<skill_dir>/scripts/` and the two
Apex files are in `<skill_dir>/assets/`. A real build starts the repository's `scripts/build_quote_to_asset.py`, so
it needs a clone or the full plugin; `--dry-run` needs only this folder. Read [toolkit-scripts.md](references/toolkit-scripts.md) for
what each file does, more examples and the known gaps.

## Quick Rules

1. **This skill builds assets through Quote → Order → Activation; it never inserts them.**
   `build_quote_to_asset.py` places the quote via Place Sales Transaction, orders
   via `createOrdersFromQuote`, and activates by the Draft → Activated transition
   — the same path a seller/admin uses, so the platform derives `LifecycleEndDate`
   and the Initial-Sale action/state period. Direct `Asset` DML skips that path. Direct
   `QuoteLineItem` DML gives un-priced lines without the derived children, and a billing frequency that differs
   from the pricing term needs an Active treatment with Change Billing Frequency
   ([billing-setup](../billing-setup/SKILL.md) item 3); use Place (`scripts/df_workshop/README.md` → *Why replay, not
   DML*).
2. **Expiry-bucket spread comes from `build_renewal_buckets.py`.** It computes the
   4 windows from *today*, back-solves `start = end − term + 1 day` (inclusive term),
   and shells out to `scripts/build_quote_to_asset.py` once
   per asset.
3. **Accounts must pre-exist.** The builder resolves accounts by name and does not
   create them. Reset an account (no existing asset for the SKU) or rely on the
   per-run `--allow-existing-asset` the driver passes, so a repeat SKU on the
   account still waits for a NEW asset id.
4. **Renewal term products skip usage verification.** `build_quote_to_asset.py`
   asserts usage buckets; the driver passes `--skip-usage-verify` by default, so a
   plain term product isn't failed for carrying none. Pass `--verify-usage` for usage-anchor SKUs (QB-DB etc.).
5. **Augment is additive, pristine-only, and read-your-work.**
   `augment_asset_lifecycle.apex` layers events onto EXISTING assets, reusing each
   asset's real PBE/PSM/`PeriodBoundary` and its **booked, post-discount** per-unit
   MRR from the Initial-Sale *state period*, never the list `UnitPrice`
   (pre-discount and per-term). It **only** touches *pristine* assets (exactly one Initial-Sale action
   and one state period) and skips any other, so a second run is a **no-op**: to rebuild, run
   `reset_augment.apex` (with `ASSET_IDS`) first. Try one asset first, then scale by `ACCOUNT_NAME_LIKE`.
   `DELTAS` are **absolute** unit changes, not a fraction of base qty. `reset_augment.apex` deletes **only** records carrying augment's provenance marker
   `RLM_AUGMENT_LIFECYCLE`, and refuses entirely an
   asset that gained real renewal/amendment history *after* augment. Before you change either script, or
   when one skips or refuses an asset, read [augment-and-reset.md](references/augment-and-reset.md).
6. **An asset's renewal term is not the quote line's `SubscriptionTerm`.** At
   activation of a new sale the asset takes `RenewalTerm`/`RenewalTermUnit` from the
   order item's pricing term and unit, only when the order has no contract and both
   values are present; amend, renew and cancel activation copy the asset's existing
   value [Platform behaviour, traced]. A longer renewal therefore needs `renewStartDate` and `renewEndDate` (an end
   date alone was refused) or a selling model whose pricing term matches, not a larger sale term [inferred].
   Read [renewal-terms.md](references/renewal-terms.md) before you promise a renewal length or date a renewal, and when
   `initiateRenewal` is refused for a missing term: the runs, both messages, `renewContractId`, the co-term end limit.
   - An asset takes both renewal fields or neither; clear a numeric one with Apex, since `sf data update record` cannot
     null it [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
   - **Renewal term error.** `initiateRenewal` returns `INVALID_API_INPUT` ("... must have values for RenewalTermUnit and
     RenewalTerm") for a Term Defined asset with a null `RenewalTerm` whose contract has no `RenewalTerm2`
     (traced: co-term contracts skip this check). On one asset, contract `RenewalTerm2` 1
     and unit Annual cleared it, as did asset values 12 and Months [Measured: 2026-12-18, 264.15.6
     (USA1016), ent-r1 harness build]; on a yearly model use asset values 1 and Annual [inferred].
   - **The renewal term number is read in the selling model's unit.** On a yearly model, a contract or asset term of
     6 Months renewed for 6 years. For a shorter or odd length pass both dates, and set both
     asset fields before a dated renewal (1 and Annual worked; a fraction is refused) [Measured: 2026-12-13, 264.15.3,
     ent-r1 harness build].
   - **Amendments can't be left out of a renewal.** If history loaded by an integration gives the wrong default start,
     pass both dates [inferred].
7. **Everything ships through a feature branch + PR.** Never commit to `main` /
   `preview/*` / `release/*`. This skill and its scripts are their own branch — adding
   them to an unrelated feature branch trips `check_branch_scope.py`.

## DO NOT

- **DO NOT** run `reset_augment.apex` unasked, or with an asset Id you did not augment: it deletes the asset's augment-marked
  `AssetAction`, `AssetActionSource` and `AssetStatePeriod` rows and rewrites the asset's current values.
- **DO NOT** insert `Asset`, `AssetStatePeriod`, or `AssetAction` to *create* an
  asset or hand-set `LifecycleEndDate` — build it through the flow so the platform
  derives lifecycle records. (The augment Apex only *adds* history to an asset the
  platform already made, and reuses that asset's own selling model.) This is the
  rule for demo renewal data. Loading a customer's installed base without its order history is a
  different job ([asset-migration.md](../asset-lifecycle-changes/references/asset-migration.md)), and Help documents inserting the records directly for it
  [Help: [direct asset creation](https://help.salesforce.com/s/articleView?id=ind.rev_asset_migration_flow_direct_assets_creation.htm&type=5), live page read 2026-12-23, not in the snapshot].
- **DO NOT** expect a second `augment_asset_lifecycle.apex` run to change an
  already-augmented asset — the pristine guard skips it (a no-op, not a duplicate
  series). `reset_augment.apex` first to rebuild the history.
- **DO NOT** point the augment Apex at a broad `ACCOUNT_NAME_LIKE` before a
  one-asset smoke run — a wrong pattern rewrites state periods on unintended
  assets. Both selectors are empty by default for this reason.
- **DO NOT** read `--skip-usage-verify` as "usage buckets don't matter here" for a
  SKU you *want* rated — it only tells the driver not to *fail* an asset for
  carrying none. `QB-DB` is fine as a plain **Term Annual** renewal asset (that is
  what the examples build); pass `--verify-usage` when you specifically want its
  usage buckets asserted.
- **DO NOT** add **Pack** (drawdown), **Commit**, or **Bundle** SKUs to `--skus` for
  a plain renewal spread — those need binding/anchor handling this driver doesn't do
  (see `build_quote_to_asset.py` `--anchor-sku` / `--link-commitment`). A usage-anchor
  SKU sold as a straight term asset (like `QB-DB` on `Term Annual`) is **not** in this
  set and is the documented default.

## Entry Conditions

| Situation | Use this skill? |
|-----------|-----------------|
| Need renewal-due assets spread across the 4 expiry windows for renewal insights | Yes |
| Give existing assets a realistic Renewal/Upsell/Downsell lifecycle timeline | Yes — the augment Apex |
| One renewable termed asset to exercise a reprice/price-revision path | Yes (or `build_quote_to_asset.py` directly for a single account) |
| A usage-rating demo (assets with usage wallets/buckets) | No → `build_quote_to_asset.py` directly (it verifies usage buckets by default — `--verify-usage` is a `build_renewal_buckets.py` flag, not one this script takes); see `usage-consumption/SKILL.md` |
| Bulk quotes, orders, invoices; no backdated assets | No → `txn-data-harness/SKILL.md` |
| Prep a DF Hands-On workshop clone | No → `df-workshop-setup/SKILL.md` |
| Renew, amend or cancel the assets once they exist (credits, Opportunity linking, stacked renewals) | No → `asset-lifecycle-changes` → `cancel-swap-and-linking.md`; timing: `lifecycle-recipes.md` |

## Workflow

### 1. Pick accounts + SKU(s)
Confirm the target accounts already exist and (ideally) carry no prior asset for
the SKU. Choose a **TermDefined** selling model **Name** that the SKU actually
offers — expiry windows need a `LifecycleEndDate`, so Evergreen/OneTime are
unsupported, and the name must exist for the SKU (e.g. QB-DB offers only
`Term Annual`; QB-DAT-THPT offers `Term Annual` and `Term Monthly`). The selling
model, not the product, dictates which line fields are legal.

### 2. Dry-run the plan (no org writes)
```bash
python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org <sf_alias_or_username> \
    --accounts "Infinitech" --skus QB-DB --per-bucket 1 \
    --term-months 12 --selling-model "Term Annual" --billing-frequency Annual --dry-run
```
Prints the bucket / start / end / sku / account for every scheduled asset.
What the builder needs on the org: [builder-org-requirements.md](references/builder-org-requirements.md).

### 3. Build the assets
Run the same command without `--dry-run`, here with `--accounts "Infinitech,Kingsbridge Digital"`. Results are
logged to one new CSV per run, `logs/renewal_bucket_results_<random>.csv`, under `RLM_OUTPUT_ROOT` if set, else the clone's
root when started inside it, else your current folder; the final summary prints the path. Total assets = `4 × --per-bucket`.

Exit 0: every build succeeded. Exit 1: one or more failed. Exit 2, no build started: a refused option or plan, no repository, `sf` CLI or sign-in, or no place for the CSV.

### 4. (Optional) Layer lifecycle history
Copy `augment_asset_lifecycle.apex` (and `reset_augment.apex` for a reset) from `<skill_dir>/assets/` to your own folder; edit
the copy, never the skill's file. Set the target selector at its top
(`ASSET_IDS` for a smoke test, then `ACCOUNT_NAME_LIKE` for the set) and adjust
`FRACS`/`CATS`/`DELTAS` if the default 6-event series isn't what you want.
```bash
sf apex run --file "<your_folder>/augment_asset_lifecycle.apex" --target-org <sf_alias_or_username>
```
Test the renewals you will demo against the assets this builds: a second renewal of an asset that already has one
was refused on one 264 build and accepted on a later one (Renewal stacking, in `asset-lifecycle-changes` → `cancel-swap-and-linking.md`).

**Auto-renew template.** It renews for a full term [Platform behaviour, traced]. In a billing org its renewal order does
not activate without the account's billing and shipping address and a bill-to contact, and the template's own activation
step still faulted [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Before enabling
auto-renew, verify the configured default workflow user and its InitiateRenewal API permission set [Help]. Read [auto-renew-template.md](references/auto-renew-template.md) before you enable, copy
or demo it, and for a one-month extension.

## Examples

**Single renewal asset per window, one product, one account:**
```bash
python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org <sf_alias_or_username> \
    --accounts "Infinitech" --skus QB-DB --per-bucket 1 \
    --term-months 12 --selling-model "Term Annual" --billing-frequency Annual
```
→ 4 assets (one in each of ≤30 / 30-60 / 60-90 / >90), all on Infinitech.

A product mix over several accounts, and augmenting one asset before the full set: [toolkit-scripts.md](references/toolkit-scripts.md) → *More examples*.

## Validation Checks

The driver's plan is deterministic offline:
```bash
python tests/test_renewal_bucket_planner.py   # offline tests; from a clone
python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org dummy \
    --accounts "A,B" --skus "QB-DB,QB-DAT-THPT" --per-bucket 2 \
    --far-bucket-days 180 --selling-model "Term Annual" --today 2026-09-10 --dry-run
```

After a build (read-only, against the org):
```bash
# assets landed in their windows (LifecycleEndDate ordering)
sf data query --target-org <sf_alias_or_username> -q "SELECT Id, Name, LifecycleStartDate, LifecycleEndDate, CurrentMrr, Product2.Name, Product2.StockKeepingUnit FROM Asset WHERE Account.Name IN ('Infinitech','Kingsbridge Digital') ORDER BY LifecycleEndDate"
# per-window count (repeat per window; ≤30 shown — use the driver's printed dates)
sf data query --target-org <sf_alias_or_username> -q "SELECT COUNT(Id) cnt, SUM(CurrentMrr) mrr FROM Asset WHERE Account.Name = 'Infinitech' AND LifecycleEndDate >= 2026-09-11T00:00:00Z AND LifecycleEndDate <= 2026-10-10T23:59:59Z"
```

After augment (doer ≠ checker — every asset should report `N+1` periods, default 7):
```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT CategoryEnum, COUNT(Id) FROM AssetAction WHERE Asset.Account.Name LIKE 'Infinitech%' GROUP BY CategoryEnum"
sf data query --target-org <sf_alias_or_username> -q "SELECT AssetId, COUNT(Id) periods FROM AssetStatePeriod WHERE Asset.Account.Name LIKE 'Infinitech%' GROUP BY AssetId"
```
State the asset count `A` (the `periods` query returns one row per asset). Expect `Initial Sale` = `A`,
`Renewals` = `4 x A`, `Upsells` = `A`, `Downsells` = `A` for the default events (`CATS` in
`augment_asset_lifecycle.apex`), and a uniform `periods` count. A short count means an asset was skipped — missing
Initial-Sale source, null lifecycle dates, or **not pristine** (it already had
lifecycle history, so augment left it untouched). The Apex logs each skip with the
reason.

> **Behavioral verification.** The two Apex scripts and the end-to-end bucket
> build write to an org and are **not** verified by the offline checks above.
> Run them against a live scratch/dev org before relying on the result or merging
> a behavioral change to them.

### Org read-back

The queries above are the read-back; the driver's own per-asset log is not. Run them with
`--target-org <sf_alias_or_username>` (the `sf` alias, not the CCI alias).

- **Bucket build (quote, order, activation):** the builder polls `Quote.CalculationStatus`, then
  `Order.CalculationStatus`, then activates the order; wait for its final summary, then read the Asset
  queries. Record `SELECT COUNT() FROM Asset WHERE Account.Name = '<Account>'` before the run: the build
  appends, so the new count must be the old plus `4 x --per-bucket` split across accounts (a
  smaller delta is a failed asset, a larger one a leftover or a second build; the bucket driver passes `--allow-existing-asset` on every run, so this count is
  the only duplicate check). Each asset's
  `LifecycleEndDate` must fall in the window the dry run printed, and `Product2.StockKeepingUnit` must be the planned SKU.
  Read `SELECT AssetId, StartDate, EndDate, Mrr FROM AssetStatePeriod WHERE AssetId IN (<asset Ids>) ORDER BY AssetId, StartDate`
  (the first period per asset is the Initial Sale) and match it to the Asset by `AssetId`: `CurrentMrr` must
  equal that period's `Mrr` (monthly: a `Term Annual` price of 12000 gives 1000), i.e. the quote line's
  net total over the term in months, within half a unit of the currency's precision where the division
  leaves a remainder. The period's `Amount` stays 0; compare the line net total with
  `SELECT AssetId, Amount FROM AssetAction WHERE CategoryEnum = 'Initial Sale' AND AssetId IN (<asset Ids>)` [Measured: 2026-12-27, 264, default scratch build]. A quote or order left Draft by a failed asset is
  also a write: `SELECT Id, Status FROM Order WHERE Status = 'Draft' AND Account.Name = '<Account>'`.
- **Augment and reset:** synchronous Apex; the `AssetAction` and `AssetStatePeriod` group-by queries
  above are the check. Expected `periods` is the same for every asset (default 7: Initial Sale plus 6);
  an asset missing from the result or with a smaller count was skipped (see the Apex log). After
  reset, group by asset (`SELECT AssetId, CategoryEnum, COUNT(Id) FROM AssetAction WHERE Asset.Account.Name LIKE '<Account>%' GROUP BY AssetId, CategoryEnum`)
  and expect each asset back to one Initial Sale action and one state period whose `EndDate` equals
  `Asset.LifecycleEndDate`, with `Asset.CurrentQuantity`, `CurrentAmount` and `CurrentMrr` equal to that period's
  values (0 if not current; [detail](../asset-lifecycle-changes/references/verification.md)). Augment is
  additive, so compare against counts taken before the run.

Before the PR, in a clone: run `python tests/test_renewal_bucket_planner.py`, then
`python scripts/ai/pr_gate.py --base origin/<base>` (the PR's base: `main` unless it targets a
`preview/<n>` or `release/<n>` branch), and follow
`doc-consistency/SKILL.md`.
