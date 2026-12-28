# Data Plan Dependency Graph

## Load Order (QB en-US)

Plans must load in dependency order. Arrows show "depends on" relationships.

```
        qb-pcm (ROOT — 28 objects)
            │   Product2, attributes, classifications, bundles, categories
            │
            ├──→ qb-pricing (16 objects)
            │       PriceBook2, PBE, PAS, PAT, adjustments
            │
            ├──→ qb-tax (9 object entries, 2 passes)
            │       LegalEntity (Upsert on Name; qb-tax owns it), TaxPolicy, TaxTreatment, TaxEngine,
            │       TaxEngineProvider (NamedCredential Readonly)
            │       │
            │       └──→ qb-billing (18 object entries, 4 passes)
            │               AccountingPeriod, LegalEntity (Readonly, created by qb-tax), BillingPolicy,
            │               treatments, PaymentTerm, GL accounts and assignment rules,
            │               PaymentRetryRuleSet/Rule
            │               MUST load after qb-tax (prepare_tax runs before prepare_billing)
            │
            ├──→ qb-rating (17 object entries, 2 passes)
            │       UoM, UoMClass, UsageResource, UsageResourceBillingPolicy, PUR, usage policies
            │       Pass 2 updates existing rows without Status; activateRatingRecords.apex activates
            │       │
            │       ├──→ qb-rating-entitlements (24 object entries, 2 passes; each pass: PURP + PUG plus 10 Readonly)
            │       │       Matches PURP and PUG on ProductUsageResourceId, resolved on the target org
            │       │
            │       └──→ qb-rates (8 object entries, 2 passes)
            │               RateCard, RateCardEntry, RABT, PriceBookRateCard
            │               MUST load after qb-rating (RCE and RABT → UsageResource)
            │               Upstream: qb-pricing (PriceBook2)
            │
            ├──→ qb-dro (17 objects)
            │       Fulfillment step definitions, decomp rules, scenarios
            │
            ├──→ qb-clm (6 objects)
            │       ObjectStateDefinition, values, transitions, actions; clause sets load in a
            │       separate step (insert_clm_clause_sets)
            │
            ├──→ qb-guidedselling-products (1 object)
            │       Product2 guided selling field updates; requires the guided selling fields
            │       that unpackaged/post_guidedselling deploys
            │       Decorator plan loaded by prepare_guidedselling in org builds
            │
            ├──→ qb-prm (5 objects, 2 passes)
            │       Account (partner), ChannelProgram, ChannelProgramLevel, ChannelProgramMember
            │       Requires the partner custom fields that unpackaged/post_prm deploys
            │
            ├──→ qb-prm-pricing (6 object entries, 3 passes)
            │       Overlay that runs after qb-prm (prepare_prm_pricing); Account, ChannelProgram,
            │       ChannelProgramLevel, ChannelProgramMember
            │       Requires the custom fields of unpackaged/post_prm and unpackaged/post_prm_pricing
            │
            └──→ qb-transactionprocessingtypes (1 object, standalone)
                    TransactionProcessingType

qb-approvals (2 objects — no product dependency)
    ApprovalAlertContentDef (requires EmailTemplate metadata); loads in step 7, before qb-pcm

scratch_data (Account, Contact, BillingAccount — no product dependency)
    Needs the currencies qb-pricing or mfg-pricing loads, and qb-billing's or mfg-billing's payment term for its
    billing account; loads in step 32, when sample_data is on

procedure-plans (6 objects, 2 passes)
    Depends on: Expression sets deployed as metadata + Connect API (creates PPD+PPDV)

qb-price-revision (2 objects, no lookups — independent)
    IndexRate, PriceRevisionPolicy → refresh Index_Rate_Decision_Table after
```

## Deletion Order

Deletions must run in reverse dependency order. SFDMU's `deleteOldData: true` handles per-object deletion in reverse array order within a plan, but cross-plan deletions must be sequenced manually.

`delete_qb_rating_data` does not need `delete_qb_rates_data` first. Measured live on a 264 org (2026-11-24): `delete_qb_rating_data` succeeds with qb-rates data present and leaves every rate record in place. No foreign key forces this order: in the 264 schema no rate object has a ProductUsageResource lookup, and RateCardEntry and RateAdjustmentByTier look up UsageResource, which `deleteQbRatingData.apex` leaves in place. Neither runs in a flow any more: the qb pricing, rates and rating plans reload in place (todo 298), so these deletes are for a manual full teardown only.

```
Delete order (for full teardown; items 1 and 2 are the usual order, not a requirement):
1. qb-rates (RateCardEntry, deactivated first; its RateAdjustmentByTier go with it → PriceBookRateCard → RateCard; `deleteQbRatesData.apex`)
2. qb-rating + qb-rating-entitlements (PUG → PURP → RatingFrequencyPolicy → UsagePrdGrantBindingPolicy → PUR → grant renewal, rollover, overage and commitment policies → UsageResourceBillingPolicy; `deleteQbRatingData.apex`. UsageResource, UnitOfMeasure and UnitOfMeasureClass stay)
3. qb-billing (Draft records only; Active BillingTreatment and BillingTreatmentItem records cannot be deleted)
4. qb-tax (TaxTreatment → TaxPolicy → TaxEngine → LegalEntity; an Active LegalEntity cannot be deleted, see below)
5. qb-pricing (adjustments → PricebookEntry → PriceAdjustmentSchedule → Pricebook2)
6. qb-dro (steps → rules → scenarios)
7. qb-pcm (bundles → products → attributes → classifications → categories)
```

LegalEntity sits under qb-tax, its owner, and goes after qb-billing, whose LegalEntyAccountingPeriod, BillingTreatment and GL records look it up. The build activates qb-billing's treatments (`activate_billing_records`), and an Active BillingTreatment or BillingTreatmentItem can never be deleted (`deleteDraftBillingRecords.apex`). LegalEntity cannot be removed either. Measured on a 264 scratch org (2026-11-30, changes rolled back): deleting an Active LegalEntity fails with `DELETE_NOT_ALLOWED`, and setting one Inactive fails while it has a LegalEntyAccountingPeriod (qb-billing loads them) or is the org-wide default. Items 3 and 4 therefore cannot be fully removed from a built org: a full teardown means a fresh org. No task or Apex in the repo deletes any qb-tax record, and the one qb-billing delete task, `delete_draft_billing_records`, removes Draft BillingTreatmentItem, BillingTreatment, BillingPolicy, PaymentTermItem and PaymentTerm only.

## Other Plan Families

| Family | Plans | Notes |
|--------|-------|-------|
| Q3 | q3-pcm, q3-pricing, q3-billing, q3-dro, q3-tax, q3-rating, q3-rating-entitlements, q3-rates | A second product line, loaded on top of qb when `qb` and `q3` are both on; mirrors qb plan shapes, and each plan runs after its qb counterpart (q3-multicurrency was split into q3-pcm + q3-pricing). q3-tax and q3-billing only map the q3 products onto qb-tax/qb-billing policies, and q3-dro only sets their decomposition scope (todo 210) |
| Manufacturing | mfg-aaf, mfg-billing, mfg-configflow, mfg-dro, mfg-guidedselling-products, mfg-pcm, mfg-pricing, mfg-rebates, mfg-tax | **9 plans, 8 wired** — mfg-pcm, mfg-pricing, mfg-tax, mfg-billing and mfg-dro load with the `mfg` flag (off by default), after the qb and q3 plans of the same kind; mfg-guidedselling-products loads in step 25 with `mfg_guidedselling` (off by default, needs `guidedselling`, `mfg` and `index_and_search`), after mfg-pcm and before mfg-dro and the search index build; mfg-aaf then loads with the `mfg_aaf` flag (off by default); mfg-rebates loads last, with `mfg_rebates` (off by default, needs `mfg_core` and `analytics`), after the calculation job its rebate type looks up; no task loads mfg-configflow. `mfg-multicurrency` was removed for being unwired with zero-byte CSVs, `mfg-guidedselling` because its questions and scripts are metadata, and `mfg-constraints-p` and `mfg-constraints-prc` because the build imports the constraint models from `datasets/constraints/mfg/` |
| Procedure Plans | procedure-plans | Depends on expression sets metadata, not on QB data |
