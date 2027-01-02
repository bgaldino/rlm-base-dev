# Renewal-asset creation toolkit: the files

Standalone `sf`-CLI toolkit (no CCI) for producing renewal-ready Revenue Cloud
**Assets** and giving them a realistic multi-year lifecycle history. Owned by the
`renewal-asset-creation` skill ([`SKILL.md`](../SKILL.md))
— read that for the full workflow, Quick Rules, and Validation Checks. This file
is the file-level reference.

The core Quote → Order → Activation flow is **not** reimplemented here: it is
`skills/usage-consumption/scripts/build_quote_to_asset.py`. A real run starts the file of that name in the repository the skill folder sits in
(the folder above `skills/` that holds a `cumulusci.yml`) and does not check whose file that is.
This skill adds the two things that script
does not do — spreading assets across the four renewal expiry windows, and
layering a Renewal/Upsell/Downsell event history onto assets that already exist.

## Files

| File | What it does | Runs |
|------|--------------|------|
| `<skill_dir>/scripts/build_renewal_buckets.py` | Computes the 4 expiry windows (≤30 / 30-60 / 60-90 / >90 days) from today, back-solves a start date per asset, and shells out to the repository's `skills/usage-consumption/scripts/build_quote_to_asset.py` once per asset. Single-SKU or product-mix; distributes across pre-existing accounts. `--dry-run` prints the plan and touches nothing. | `python3` |
| `<skill_dir>/assets/augment_asset_lifecycle.apex` | **Additive, post-run, pristine-only.** Layers contiguous Renewal/Upsell/Downsell `AssetAction` + `AssetActionSource` + `AssetStatePeriod` records onto assets a run already created, reusing each asset's REAL PricebookEntry / ProductSellingModel / pricing / `PeriodBoundary` and deriving amounts from the Initial-Sale **action** (booked, post-discount — never the list `UnitPrice`; prorated to the term left after the event) and MRR from the Initial-Sale **state period** (not per-term `UnitPrice`). Only touches assets with exactly one Initial-Sale action + one state period; assets that already carry history are skipped. `DELTAS` are absolute unit changes. Never creates or reprices assets. Target via `ASSET_IDS` (smoke) or `ACCOUNT_NAME_LIKE` (full set) — both empty by default, so it no-ops until you set one. | `sf apex run` |
| `<skill_dir>/assets/reset_augment.apex` | Undo an augment run on `ASSET_IDS`. Deletes **only** records carrying augment's provenance marker (`AssetActionSource.ExternalReference` / `AssetStatePeriod.SegmentName` = `RLM_AUGMENT_LIFECYCLE`) — never by the generic `Type='Change'`. **Preflighted:** before any DML it verifies the surviving (unmarked) records are exactly one action + one state period; an asset that gained REAL renewal/amendment history after augment is **refused entirely** (no delete, no restore, logged), since the restore would otherwise overlap/clobber it. Eligible assets have their surviving Initial-Sale period restored to the full window. A second augment run is a no-op (the pristine guard skips already-augmented assets, not layering a duplicate series), so reset first to rebuild the series. | `sf apex run` |

## The `build_quote_to_asset.py --skip-usage-verify` flag

`build_quote_to_asset.py` was written for **usage-anchor** products and asserts
that each new asset carries usage buckets. A plain renewal term product carries
none, so `build_renewal_buckets.py` passes `--skip-usage-verify` by default
(pass `--verify-usage` to re-enable it for QB-DB and other usage anchors). The
asset's existence is still confirmed either way.

## Quick start

```bash
# 1. dry-run the plan (no org writes)
python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org <alias> \
    --accounts "Infinitech" --skus QB-DB --per-bucket 1 \
    --term-months 12 --selling-model "Term Annual" --billing-frequency Annual --dry-run

# 2. build the assets (one per bucket)
python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org <alias> \
    --accounts "Infinitech,Kingsbridge Digital" --skus QB-DB \
    --per-bucket 1 --term-months 12 --selling-model "Term Annual" --billing-frequency Annual

# 3. (optional) layer lifecycle history: copy the file to your own folder, once
cp "<skill_dir>/assets/augment_asset_lifecycle.apex" .
```

Set `ASSET_IDS` (one id first) or `ACCOUNT_NAME_LIKE` at the top of the copy; with neither it does nothing. Then run the copy:

```bash
sf apex run --file augment_asset_lifecycle.apex --target-org <alias>
```

## More examples

**Product mix, several accounts, 2 per bucket:**

```bash
python3 "<skill_dir>/scripts/build_renewal_buckets.py" --target-org <alias> \
    --accounts "Acme,Globex" --skus "QB-DB,QB-DAT-THPT" --per-bucket 2 \
    --term-months 12 --far-bucket-days 180 --selling-model "Term Annual" --billing-frequency Annual
```

→ 8 assets; each bucket gets one QB-DB and one QB-DAT-THPT, distributed round-robin across Acme and Globex.
`--far-bucket-days 180`, not the 365 default, because with `--per-bucket` 2 or more the >90 window's outer edge
back-solves `start = end - term + 1 day`; a far edge past the term would start the asset in the future, which the
planner rejects.

**Augment one asset, then the full set** (in your copy of the file):

```bash
# 1) ASSET_IDS = { '02i...' }, then:
sf apex run --file augment_asset_lifecycle.apex --target-org <alias>
# 2) verify (SKILL.md, Validation Checks), then ACCOUNT_NAME_LIKE = 'Infinitech%' (clear ASSET_IDS) and run it again.
```

→ each asset ends with 1 Initial Sale and 6 Change events, and 7 contiguous state periods.

## Known gaps

- Before the first build the driver looks for the `sf` CLI and runs `sf org display` for the target once; if either
  fails it exits 2. A sign-in that has expired or was revoked can pass that look, because `sf org display` reads the
  stored sign-in. The builds then fail and the driver exits 1. The same holds for a value only the builder can judge,
  such as an unknown account or SKU.
- An empty `--today` counts as not given. The driver does not check `--timeout` or `--interval`; the builder refuses
  a timeout below 1 or a negative interval before any org call, so every build fails and the driver exits 1.
- The driver starts each remaining build after one fails; it does not stop at the first failure.

## Provenance

Ported from an earlier toolkit. This repo version reuses the
existing `build_quote_to_asset.py` for the per-asset flow rather than shipping a
second Quote → Order → Activation implementation, and drops that toolkit's config runner
in favor of the driver above. The lifecycle-augment Apex is a faithful port with
org-specific defaults removed.
