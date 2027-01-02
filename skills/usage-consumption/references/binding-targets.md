# Grant Binding Targets: Account, Contract, Custom Object, Asset

Read this when several assets should share one usage grant, when a wallet belongs to an account,
a contract or a tenant instead of an asset, or when a bound asset's rates or rated rows seem to
be missing. Parent skill: [SKILL.md](../SKILL.md). Choosing the design-time policy:
[usage-setup.md](usage-setup.md).

Unless a line says otherwise, everything here is
[Measured: 2026-12-24, 264, fresh Enterprise scratch, harness build], with `QB-DB` (an Anchor)
and `QB-DAT-THPT` (a Pack), USD, one closed month of usage.

## Two settings, and which one decides

| Where | Field | Role |
|-------|-------|------|
| Design time | `UsagePrdGrantBindingPolicy` (`GrantBindingType`, `GrantBindingTargetType`) | Whether a line *must* have a target |
| Runtime | `QuoteLineItem.BindingInstanceTargetId` | The actual target: an account, contract, `BindingObjectCustomExt`, asset or quote line |

Whenever a sale with a target was accepted, the target took effect whatever the policy said:

| Design-time policy | Runtime target | Result |
|--------------------|----------------|--------|
| Self | none | The asset is its own target |
| Self | the quote's account, a contract, a custom object | Activates, and the binding is used. No matching policy row is needed |
| Target / Product (a Pack) | an account | Activates, and the binding is used |
| Target / Account | none | The quote and order are created, then **activation fails**: "missing a binding instance". The account isn't filled in for you |
| Self | another account, or another account's contract | Refused when the quote is placed: the target must match the quote's account |
| Target / Product (a Pack) | an anchor asset that is itself bound to the account | Refused when the quote is placed: "We couldn't bind the usage resource". Bind the pack to the account |

The quote line's *Manage Usage Resources* window also offers every type whatever the policy
[Measured: 2026-07-25, a TSO org of the 262 line by date, release not
recorded; not re-checked on 264], so a rep can bind a Self product by accident, for good.

So a non-Product target needs no new data in the `qb-rating` plan. Changing a product's policy to
Target only adds the requirement: a sale that doesn't pass a target then fails at activation.

**One policy per product.** A second `UsagePrdGrantBindingPolicy` row for the same product is
refused, whatever its type ("Select a Product that's not already associated with another Usage
Product Grant Binding Policy"). To change the type, update the row. `Target` needs a target type,
and `Self` refuses one.

## What a bound asset creates

| | Self (no target) | Account, contract or custom object |
|---|---|---|
| Rates | `AssetRateCardEntry`, on the asset | `BindingObjectRateCardEntry`, on the target, with `SourceAssetId` naming the asset. **No** `AssetRateCardEntry` |
| Policies | `BindingObjUsageRsrcPlcy` on the asset | `BindingObjUsageRsrcPlcy` on the target, created once for the first asset |
| Entitlement account | One `UsageEntitlementAccount` per asset | One per target. Two assets and a pack shared it on an account; sharing on a contract or custom object was not run |
| Rated rows | One `UsageRatableSummary` per asset, resource and period, `AssetId` set | One per **target**, resource and period, **`AssetId` empty** |

The platform writes the rate, policy, entitlement account and bucket rows when the order is activated.
Don't seed them.

**Sharing is real, and so is the shared tier.** Two `QB-DB` assets on one account, 30 TB of storage
each: the two 10 TB grants pool, and one row rates 40 TB at the 25 to 100 TB rate, 600.00. Rated
separately they would be 20 TB each at the 10 to 25 TB rate, 500.00 in all. A shared wallet can
therefore cost the customer *more* when the rate rises with volume. Check the tiers before you
recommend it. A pack bound to the same account adds its grant to the account's data transfer
wallet, which the first `QB-DB` had created empty: 150 GB of transfer against the pack's 100 GB grant
rated 50 GB.

**Billing splits the pooled result back by asset.** `UsageBillingPeriodItem` has one row per
anchor asset and resource, with `AssetId` set. In the 40 TB case the rows were 10 TB for 150.00
and 30 TB for 450.00 although both assets used 30 TB, so don't expect an even split; only the sum
matches the rated row.

**Currency.** `BindingObjectRateCardEntry` has no `CurrencyIsoCode`; the currency is its
`RateUnitOfMeasureId`. One `QB-DB` bound to a GBP account got GBP rate units, and its rated rows and
billing items came out in GBP: 40 TB at 11.22 = 448.80 and 5,000 minutes at 0.0037 = 18.50.

Where the target id appears: `BindingInstanceTargetId` on `QuoteLineItem`, `OrderItem`, `Asset`
and `AssetStatePeriod` (empty for Self), and `GrantBindingTargetId` on
`TransactionUsageEntitlement`, `UsageEntitlementAccount`, `UsageSummary`, `UsageRatableSummary` and
`UsageBillingPeriodItem` (the asset's own id for Self). **Join rated rows on
`GrantBindingTargetId`, not on `AssetId`.** `validateRatedUsage.apex` and `qb_usage.py report` do.
Because one row covers every asset on the target, the validator can't tell whether each asset's usage
is in it; it prints a `NOT CHECKED` line, and you compare the quantity with the journals.

**A bound asset's rates are on its target.** The usage uploader on the Asset page and on the Account page's Add
Usage sub-tab shows them once a usage resource is picked. For every asset, `RLM_UsageUploaderController.getRatesForAsset`
reads both the asset's own `AssetRateCardEntry` rows and the `BindingObjectRateCardEntry` rows that name it in
`SourceAssetId`. They are the rates this asset brought, not always the ones the target is rated at (last paragraph
of [A negotiated rate](#a-negotiated-rate-can-leave-the-other-resources-unrated)). The tiers shown come from the
catalog's `RateAdjustmentByTier` rows, not from negotiated tier rows on the asset or the target. An org built before
this was added shows no rates for a bound asset.

**Who sees them.** `BindingObjectRateCardEntry` is Private by default, but on one Developer org ownership did not
decide who read the rows. The sales rep persona, who has no role, saw a bound asset's rates on the Asset page while
the admin owned the rows. With a non-admin integration user as owner, a rolled-back test returned the same rates to
the persona; the page was not looked at in that case. A test user without object read on Account got none of the rows
on accounts, and one without read on `BindingObjectCustomExt` none of the rows on a custom object [Measured:
2026-12-25, 264, Developer scratch]. A user who can read Account but not that account was not measured.
The user also needs a Rate Management permission, which the persona has through the managed `RatingRunTimeUser` set.
The page doesn't say that access is the reason when rates are missing. Detail:
`docs/references/revenue-cloud-permissions.md` → *Record sharing*. To query the rates:
`SELECT UsageResource.Code, NegotiatedRate, RateCardEntry.Rate, RateUnitOfMeasure.UnitCode, RateCard.Name FROM BindingObjectRateCardEntry WHERE SourceAssetId = '<asset>'`.
`RateCardEntry.Rate` is empty on a tier row, whose rates are in `RateAdjustmentByTier`.

Record usage against an asset, as always. Any asset bound to the target feeds its wallet.
`GET /revenue/usage-management/binding-objects/{id}/actions/usage-details?effectiveDate=<yyyy-mm-dd>`
takes the **target's** id; for an asset bound to something else it returns no records and no error.

## `BindingObjectCustomExt`

A named record (`Name` and an owner) that stands for something outside Salesforce, such as a
tenant. A fresh org has none, so the Custom lookup on a quote line is empty until someone creates
one. Create it per customer when it's needed; this repo seeds none on purpose, because a
placeholder tenant can end up bound to a real asset for good. Only Rate Management admins can create one
[Dev guide: sforce-api-objects-bindingobjectcustomext]. Nothing on it names a customer, so
`build_quote_to_asset.py` can't check that the one you pass is the right customer's.
For users to pick a record they don't own, set the object's default sharing to
Public Read Only [Help: ind.qocal_usageselling_record_sharing_settings].

## Sell one

```bash
python3 "<skill_dir>/scripts/build_quote_to_asset.py" --target-org <sf_alias_or_username> --accounts "<account>" \
    --sku QB-DB --start <first day of a month that ended more than three days ago> --end <day before an anniversary> --binding-target account
```

Repeat with `--allow-existing-asset` for a second asset bound to the same account. For a contract or a
custom object, pass its record id instead of `account`. The contract can be Draft.

## DO NOT

- **DO NOT** bind a real customer's asset to try it out. The target can't be changed once the asset
  exists [Help: ind.qocal_grant_binding].
- **DO NOT** bind a commitment product; link it with `UsageCmtAssetRelatedObj`
  ([building-usage-assets.md](building-usage-assets.md)).
- **DO NOT** read missing `AssetRateCardEntry` rows, or a rated row with no asset, as a failed build
  before checking whether the asset is bound.
- **DO NOT** assume the target's type is checked against the policy. It isn't: a pack whose
  policy says Product activated with an account.

## A negotiated rate can leave the other resources unrated

Not specific to binding, but it looks like a binding fault. A quote line normally has no
`QuoteLineRateCardEntry`, and activation copies the catalog's rates for every resource. With one entry
inserted by DML (storage negotiated to 7), activation copied **only that entry**: storage rated at 7,
and the CPU row ended `RatingFailed`, "We couldn't find the net unit rate and the total amount". An
account-bound asset and a Self asset failed the same way. If you negotiate a line this way, give it an
entry for every resource it uses [inferred; not measured]. Negotiating in the UI wasn't tried.

One target holds one rate per resource. When assets on the same target carry different negotiated
rates, Usage Management picks the cheapest, and a later asset or pack overrides the existing rates
[Help: ind.qocal_grant_binding], so one deal's rate can reprice the others.

## Validation Checks

### Org read-back

- **After the sale.** Wait for the asset (the script does). Query
  `SELECT BindingInstanceTargetId, BindingInstanceTarget.Type FROM Asset WHERE Id = '<asset>'` and
  compare with the target you meant. Then
  `SELECT COUNT() FROM BindingObjectRateCardEntry WHERE SourceAssetId = '<asset>'`: above 0 for an
  account, contract or custom object (5 for `QB-DB`).
- **After rating.** Orchestrate and wait as in [SKILL.md](../SKILL.md) step 3, then query
  `SELECT UsageResource.Code, OverageQuantity, NetUnitRate, TotalAmount, Status FROM UsageRatableSummary WHERE GrantBindingTargetId = '<target>'`
  and compare with the pooled arithmetic: all bound assets' usage, less all their grants, at the
  tier that total reaches. Then run `validateRatedUsage.apex`.

## Not measured

- More than one asset, or a pack, on a contract or custom object.
- Rating of token products on an account. `QB-DB-TOKEN` and `QB-TOKENS-PACK` were sold onto one
  account and share its wallet, but no usage was recorded.
- Completing a sale with the target picked in the quote line UI (these ran through Place Sales
  Transaction). For a user other than an admin, only reading a bound asset's rates was measured (the page as
  the sales rep persona, the rows also as test users): not a sale, recording usage, or anything on an org where Account is Private.
- A commitment linked to an anchor that is itself bound to an account, contract or custom object.
- Ramped lines. `build_quote_to_asset.py` refuses `--binding-target` with `--ramp-years`.
- Amending, renewing or cancelling one of several assets that share a wallet.
- Different negotiated rates on one target.
- Invoicing a shared wallet.
- Currencies other than USD and GBP, and a non-USD wallet shared by more than one asset.
- Reloading `qb-rates` while `BindingObjectRateCardEntry` rows exist.
