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
  version: "1.1.0"
  writes_org: "true"
  min_door: "workstation"
  full_doors: "build"
---

# Renewal Asset Creation — expiry-bucket spread + lifecycle event history

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: the `sf` CLI or Python, and the repository files a step names (plugin or clone). To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to produce renewal-ready Revenue Cloud **Assets** the realistic
way — Quote → Order → Activation, so every lifecycle field (`LifecycleEndDate`,
state periods) is platform-derived, never hand-inserted — spread across the four
renewal **expiry windows** (≤30 / 30-60 / 60-90 / >90 days), and optionally give
them a multi-year Renewal/Upsell/Downsell **event history** for renewal
revenue-insights and renewal-quote testing.

The toolkit lives in `scripts/renewal_assets/`; its file-level reference is
`scripts/renewal_assets/README.md`. The per-asset Quote → Order → Activation flow
is **reused** from `scripts/build_quote_to_asset.py` — this skill does not
reimplement it.

Ported from an internal eng toolkit (the `create-revenue-asset-from-quote`
skill), adapted to this repo's conventions
(v68.0, feature-branch + PR, reuse of the existing builder).

## Quick Rules

1. **This skill builds assets through Quote → Order → Activation; it never inserts them.**
   `build_quote_to_asset.py` places the quote via Place Sales Transaction, orders
   via `createOrdersFromQuote`, and activates by the Draft → Activated transition
   — the same path a seller/admin uses, so the platform derives `LifecycleEndDate`
   and the Initial-Sale action/state period. Direct `Asset` DML skips that path, and direct
   `QuoteLineItem` DML with a billing frequency that differs from the pricing term needs an
   Active treatment with Change Billing Frequency
   ([billing-setup](../billing-setup/SKILL.md) item 3), and in any case gives un-priced lines
   without the derived children; use Place (`scripts/df_workshop/README.md` → *Why replay, not
   DML*).
2. **Expiry-bucket spread comes from `build_renewal_buckets.py`.** It computes the
   4 windows from *today*, back-solves `start = end − term + 1 day` (inclusive term),
   and shells out to the
   builder once per asset. There is no second flow implementation to keep in sync.
3. **Accounts must pre-exist.** The builder resolves accounts by name and does not
   create them. Reset an account (no existing asset for the SKU) or rely on the
   per-run `--allow-existing-asset` the driver passes so a repeat SKU on the same
   account still waits for a genuinely NEW asset id.
4. **Renewal term products skip usage verification.** `build_quote_to_asset.py`
   asserts usage buckets (it was built for usage anchors); the driver passes
   `--skip-usage-verify` by default so a plain term product isn't failed for
   carrying none. Pass `--verify-usage` for usage-anchor SKUs (QB-DB etc.).
5. **Augment is additive, pristine-only, and read-your-work.**
   `augment_asset_lifecycle.apex` layers events onto EXISTING assets, reusing each
   asset's real PBE/PSM/`PeriodBoundary` and its **booked, post-discount** per-unit
   amount + MRR from the Initial-Sale *state period* (never the list `UnitPrice`,
   which is both pre-discount and per-term — so a discounted asset is not repriced
   to list). It **only** touches *pristine* assets — exactly one Initial-Sale action
   and one state period; any asset that already carries lifecycle history is skipped
   (logged), never modified. A second run is a **no-op** — the pristine guard skips
   an already-augmented asset rather than layering a duplicate series, so
   `reset_augment.apex` first to rebuild. Smoke on one `ASSET_IDS`, verify, then scale
   by `ACCOUNT_NAME_LIKE`.
   `DELTAS` are **absolute** unit changes (not a fraction of base qty) — tune them to
   your qty. `reset_augment.apex` deletes **only** records carrying augment's
   provenance marker (`AssetActionSource.ExternalReference` /
   `AssetStatePeriod.SegmentName` = `RLM_AUGMENT_LIFECYCLE`), never by the generic
   `Type='Change'` — and is **preflighted**: an asset that gained real
   renewal/amendment history *after* augment (surviving unmarked action/period count
   ≠ 1) is refused entirely, so the restore step can't overlap or clobber genuine
   history.
6. **An asset's renewal term is not the quote line's `SubscriptionTerm`.** At
   activation of a new sale the asset takes `RenewalTerm`/`RenewalTermUnit` from the
   order item's pricing term and unit, only when the order has no contract and both
   values are present; amend, renew and cancel activation copy the asset's existing
   value [Platform behaviour, traced]. One measurement saw a line sold for 3 Annual
   give an asset renewal term of 1 Annual [Measured: 2026-11-11, 264, scratch],
   consistent with the selling model's pricing term. A longer renewal therefore needs a renewal start and end date (`renewStartDate` and `renewEndDate`; an end date alone was refused, step 4) or a selling model whose
   pricing term matches, not a larger sale term [inferred]. How the line's pricing
   term is populated was not fully traced.
   An order linked to a contract with `RenewalTerm2` 1 and unit Annual (set before activation) left the
   asset's `RenewalTerm` and `RenewalTermUnit` null [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
   An asset takes both renewal fields or neither ("Provide values for both Renewal Term Unit and Renewal Term, or
   neither."); `sf data update record` cannot null a numeric field, so clear one with Apex. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
   **Renewal term error.** `initiateRenewal` on a Term Defined asset whose `RenewalTerm` is null, with a contract
   that has no `RenewalTerm2`, returns `INVALID_API_INPUT`: "We couldn't renew the assets. All assets in a request
   must have values for RenewalTermUnit and RenewalTerm." Two fixes cleared it on one asset (Additional API Flex,
   selling model Term Annual, Term Defined): the contract with `RenewalTerm2` 1 and unit Annual set (the asset stayed
   null and the renewal succeeded), and asset values 12 and Months (this cleared the error only; on a yearly model
   the 12 would be read as years [inferred from the unit rule below], so use 1 and Annual). Other products, selling models and values were
   not tested. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
   By the traced check, it reads the term only, so the unit set alongside it in the run is not shown to
   matter; it is skipped for co-term contracts, and a bundle root is checked through its termed child [Platform
   behaviour, traced]. The date-format and amendment-window refusals for the same
   calls, and the full error table, are in
   [`asset-lifecycle-changes/references/amend-contract-assets.md`](../asset-lifecycle-changes/references/amend-contract-assets.md).
   A second message, "All assets in a request must have values for RenewalTermUnit, RenewalTerm, and
   RenewalPricingType.", is raised for assets with a `LifecycleEndDate` [Platform behaviour, traced]. [Open: reproduce the message
   and establish whether `initiateRenewal` reaches that path.] The Asset API documents a `RenewalPricingType` field
   (API 55.0+) [Dev guide: sforce_api_objects_asset.htm], and `docs/erds/erd-data.json` lists it, but on this org it is absent from the Asset describe and from
   `Schema` field maps, and a SOQL select of it fails, run as System Administrator; that contradicts the
   documentation. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
   Passing `renewContractId` sets `Quote.ContractId` on the renewal quote; without it `Quote.ContractId` is null. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
   Called without `renewContractId`, the renewal quote started the day after the old end date. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
   **The renewal term number is read in the selling model's unit.** On a yearly model, a contract or asset term of
   6 Months renewed for 6 years. For a shorter or odd length pass both `renewStartDate` and `renewEndDate`; the price
   prorates by day (6 months gave a term count of 0.4959). With the asset's renewal
   fields blank and a term on the contract, a renewal without dates used the contract's term, but a dated one was
   refused, with or without `renewContractId`. Set both asset fields before a dated renewal (1 and Annual worked; a fraction is refused). On a cotermed
   contract named in `renewContractId`, the end can't pass the contract's end; with no dates it ended on it.
   [Measured: 2026-12-13, 264.15.3, ent-r1 harness build]
   **Amendments can't be left out of a renewal.** `AssetAction` and `AssetStatePeriod` have no status field, so
   if history loaded by an integration gives the wrong default start, pass both dates [inferred].
7. **Everything ships through a feature branch + PR.** Never commit to `main` /
   `preview/*` / `release/*`. This skill and its scripts are their own branch — adding
   them to an unrelated feature branch trips `check_branch_scope.py`.

## DO NOT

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
  usage buckets asserted. The default (`QB-DB` without `--verify-usage`) is
  supported and intentional — the two are not in conflict.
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
| Seed transaction/invoice demo data (stops before assets) | No → `txn-data-harness/SKILL.md` |
| Prep a DF Hands-On workshop clone | No → `df-workshop-setup/SKILL.md` |
| Renew, amend or cancel the assets once they exist (credits, Opportunity linking, stacked renewals) | No → `asset-lifecycle-changes` → `cancel-swap-and-linking.md` |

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
python scripts/renewal_assets/build_renewal_buckets.py --org <sf_alias_or_username> \
    --accounts "Infinitech" --skus QB-DB --per-bucket 1 \
    --term-months 12 --selling-model "Term Annual" --billing-frequency Annual --dry-run
```
Prints the bucket / start / end / sku / account for every scheduled asset.

### 3. Build the assets
Drop `--dry-run`. Each asset is built by `build_quote_to_asset.py`; results are
logged to a unique per-run CSV in the OS temp dir (the path is printed in the
final summary). Total assets = `4 × --per-bucket`.
```bash
python scripts/renewal_assets/build_renewal_buckets.py --org <sf_alias_or_username> \
    --accounts "Infinitech,Kingsbridge Digital" --skus QB-DB \
    --per-bucket 1 --term-months 12 --selling-model "Term Annual" --billing-frequency Annual
```

### 4. (Optional) Layer lifecycle history
Edit the target selector at the top of `augment_asset_lifecycle.apex`
(`ASSET_IDS` for a smoke test, then `ACCOUNT_NAME_LIKE` for the set) and adjust
`FRACS`/`CATS`/`DELTAS` if the default 6-event series isn't what you want.
```bash
sf apex run --file scripts/renewal_assets/augment_asset_lifecycle.apex --target-org <sf_alias_or_username>
```
Test the renewals you will demo against the assets this builds: a second renewal of an asset that already has one
was refused on one 264 build and accepted on a later one ([Renewal stacking](../asset-lifecycle-changes/references/cancel-swap-and-linking.md#linking-a-renewal-or-amendment));
renewal timing, Opportunity linking and credits are in `asset-lifecycle-changes`.

**What the auto-renew template passes.** It sends `initiateRenewal` only the asset ids and the output type
[Platform behaviour, traced], so it renews for a full term: a copy renewed a 12-month asset for 12 more months. For a one-month
extension, pass both `renewStartDate` (the day after the asset's end) and `renewEndDate`; an end date alone was refused
("Enter a renewal term start date"). A copy that did so created a one-month order; once the bill-to contact and addresses were set on it
by hand and it was activated (next paragraph), the asset ran one month longer. In a flow
formula `DATETIMEVALUE(TEXT(date))` gave null, and with null dates the action renewed for the full term;
`DATETIMEVALUE(TEXT(date) & " 00:00:00")` worked [Measured: 2026-12-11, 264.15.2, ent-r0 harness build].

**Auto-renew template, measured.** Scheduled copies of the auto-renew template selected only assets whose quote line
carried the auto-renew flag and created one Draft renewal order each (an unflagged control got none). In a billing org
that order does not activate on its own: activation is refused without the account's billing and shipping address and a
bill-to contact, so the flow needs a step that stamps them after the renewal action, and in the measured org the
template's own activation step still faulted, so a separate pass set the order Activated. Activation then produced the
renewed state period and a "Change / Renewals" action. In this run the scheduled copy ran as the user who deployed it, so
it did not exercise the auto-renew prerequisite that the default workflow user has the InitiateRenewal API permission set
[Help: `ind.qocal_flow_templates_automate_renewal_opportunity_creation_and_asset_renewal`]. Before enabling auto-renew,
verify the configured default workflow user and that permission set [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].

Re-running? `reset_augment.apex` (scoped to `ASSET_IDS`) first — augment is additive.

## Examples

**Single renewal asset per window, one product, one account:**
```bash
python scripts/renewal_assets/build_renewal_buckets.py --org rlm-base__beta \
    --accounts "Infinitech" --skus QB-DB --per-bucket 1 \
    --term-months 12 --selling-model "Term Annual" --billing-frequency Annual
```
→ 4 assets (one in each of ≤30 / 30-60 / 60-90 / >90), all on Infinitech.

**Product-mix, multiple accounts, 2 per bucket:**
```bash
python scripts/renewal_assets/build_renewal_buckets.py --org rlm-base__beta \
    --accounts "Acme,Globex" --skus "QB-DB,QB-DAT-THPT" --per-bucket 2 \
    --term-months 12 --far-bucket-days 180 --selling-model "Term Annual" --billing-frequency Annual
```
→ 8 assets; each bucket gets one QB-DB + one QB-DAT-THPT, distributed round-robin
across Acme and Globex. (`Term Annual` is used because it is the one TermDefined
model both SKUs share — QB-DB has no `Term Monthly`.) `--far-bucket-days 180` (not
the 365 default) because with `--per-bucket >= 2` the >90 window's outer edge
back-solves `start = end - term + 1 day`; a far edge past the ~360-day term would start the
asset in the future, which the planner rejects.

**Augment a smoke asset, then the full set:**
```bash
# 1) ASSET_IDS = { '02i...' } in augment_asset_lifecycle.apex, then:
sf apex run --file scripts/renewal_assets/augment_asset_lifecycle.apex --target-org rlm-base__beta
# 2) verify (below), then ACCOUNT_NAME_LIKE = 'Infinitech%' (clear ASSET_IDS), re-run.
```
→ each asset ends with 1 Initial Sale + 6 Change events and 7 contiguous state periods.

## Validation Checks

Scripts compile and the driver's plan is deterministic offline:
```bash
python -m py_compile scripts/build_quote_to_asset.py scripts/renewal_assets/build_renewal_buckets.py
python tests/test_renewal_bucket_planner.py   # offline unit tests for the planner functions
python scripts/renewal_assets/build_renewal_buckets.py --org dummy \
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
  appends, so after it the count must be before plus `4 x --per-bucket` split across the accounts (a
  smaller delta is a failed asset, a larger one a leftover or a second build; the bucket driver passes `--allow-existing-asset` on every run, so this count is
  the only duplicate check). Each asset's
  `LifecycleEndDate` must fall in the window the dry run printed, and `Product2.StockKeepingUnit` must be the planned SKU.
  Read `SELECT AssetId, StartDate, EndDate, Mrr, Amount FROM AssetStatePeriod WHERE AssetId IN (<asset Ids>) ORDER BY AssetId, StartDate`
  (the first period per asset is the Initial Sale) and match it to the Asset by `AssetId`: `CurrentMrr` must
  equal that period's `Mrr` (monthly: a `Term Annual` price of 12000 gives 1000), i.e. the quote line's
  net total over the term in months, within half a unit of the currency's precision where the division
  leaves a remainder; `Amount` must
  equal the line net total. A quote or order left Draft by a failed asset is
  also a write: `SELECT Id, Status FROM Order WHERE Status = 'Draft' AND Account.Name = '<Account>'`.
- **Augment and reset:** synchronous Apex; the `AssetAction` and `AssetStatePeriod` group-by queries
  above are the check. Expected `periods` is the same for every asset (default 7: Initial Sale plus 6);
  an asset missing from the result or with a smaller count was skipped (see the Apex log). After
  reset, group by asset (`SELECT AssetId, CategoryEnum, COUNT(Id) FROM AssetAction WHERE Asset.Account.Name LIKE '<Account>%' GROUP BY AssetId, CategoryEnum`)
  and expect each asset back to one Initial Sale action and one state period whose `EndDate` equals
  `Asset.LifecycleEndDate`, with `Asset.CurrentQuantity`, `CurrentAmount` and `CurrentMrr` equal to that period's
  values (0 when it is not current now). Augment is
  additive, so compare against counts taken before the run.

Before the PR: `python -m py_compile scripts/renewal_assets/*.py`, run
`python scripts/ai/pr_gate.py --base origin/<base>` (the PR's base: `main` unless it targets a
`preview/<n>` or `release/<n>` branch), and follow
`doc-consistency/SKILL.md` (this skill is registered in `AGENTS.md`).
