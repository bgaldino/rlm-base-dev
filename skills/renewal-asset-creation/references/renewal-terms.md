# Renewal Term and Dates: Measured Detail

Sub-file of [SKILL.md](../SKILL.md). Full detail for Quick Rule 6. Read it before you promise a renewal length, when an
asset's `RenewalTerm` or `RenewalTermUnit` is blank or not what the sale suggests, when `initiateRenewal` is refused for a
missing term, and before a renewal that is shorter than, or a fraction of, the selling model's period.

## Where the asset's renewal term comes from

**An asset's renewal term is not the quote line's `SubscriptionTerm`.** At
activation of a new sale the asset takes `RenewalTerm`/`RenewalTermUnit` from the
order item's pricing term and unit, only when the order has no contract and both
values are present; amend, renew and cancel activation copy the asset's existing
value [Platform behaviour, traced]. One measurement saw a line sold for 3 Annual
give an asset renewal term of 1 Annual [Measured: 2026-11-11, 264, scratch],
consistent with the selling model's pricing term. A longer renewal therefore needs a renewal start and end date (`renewStartDate` and `renewEndDate`; an end date alone was refused, [auto-renew-template.md](auto-renew-template.md)) or a selling model whose
pricing term matches, not a larger sale term [inferred]. How the line's pricing
term is populated was not fully traced.
An order linked to a contract with `RenewalTerm2` 1 and unit Annual (set before activation) left the
asset's `RenewalTerm` and `RenewalTermUnit` null [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
An asset takes both renewal fields or neither ("Provide values for both Renewal Term Unit and Renewal Term, or
neither."); `sf data update record` cannot null a numeric field, so clear one with Apex. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]

## Renewal term error

`initiateRenewal` on a Term Defined asset whose `RenewalTerm` is null, with a contract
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
[`asset-lifecycle-changes/references/amend-contract-assets.md`](../../asset-lifecycle-changes/references/amend-contract-assets.md).

## The second message, and `RenewalPricingType`

A second message, "All assets in a request must have values for RenewalTermUnit, RenewalTerm, and
RenewalPricingType.", is raised for assets with a `LifecycleEndDate` [Platform behaviour, traced], but neither `initiateRenewal` nor the
Connect `assets/actions/renew` returned it. [Measured: 2026-12-27, 264, default scratch build] What they returned for one asset:

| Asset | Result |
|---|---|
| Term Annual with an end date and no contract, `RenewalTerm` and unit empty, with or without dates | The first message, without `RenewalPricingType` |
| Term Annual, both values set | Renewal quote created |
| Evergreen, no end date, both values empty (`initiateRenewal` only) | Renewal quote created |
| Evergreen cancelled from a future date (so it has an end date), both values empty | "We couldn't renew the asset because it's already been canceled." |
| Evergreen whose `LifecycleEndDate` was set by a direct update, term set (`initiateRenewal` only) | "The asset state periods must be continuous through the asset lifecycle. …" |

So the second message was not seen in these cases; `RenewalTerm` and `RenewalTermUnit` are the fields to fill. The Asset API documents a `RenewalPricingType` field
(API 55.0+) [Dev guide: sforce_api_objects_asset.htm], and `docs/erds/erd-data.json` lists it, but on the org measured on 18 December it is absent from the Asset describe and from
`Schema` field maps, and a SOQL select of it fails, run as System Administrator; that contradicts the
documentation. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] The describe on a default build still has no such field. [Measured: 2026-12-27, 264, default scratch build]

## `renewContractId`

Passing `renewContractId` sets `Quote.ContractId` on the renewal quote; without it `Quote.ContractId` is null. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
Called without `renewContractId`, the renewal quote started the day after the old end date. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]

## The term number is read in the selling model's unit

**The renewal term number is read in the selling model's unit.** On a yearly model, a contract or asset term of
6 Months renewed for 6 years. For a shorter or odd length pass both `renewStartDate` and `renewEndDate`; the price
prorates by day (6 months gave a term count of 0.4959). With the asset's renewal
fields blank and a term on the contract, a renewal without dates used the contract's term, but a dated one was
refused, with or without `renewContractId`. Set both asset fields before a dated renewal (1 and Annual worked; a fraction is refused). On a cotermed
contract named in `renewContractId`, the end can't pass the contract's end; with no dates it ended on it.
[Measured: 2026-12-13, 264.15.3, ent-r1 harness build]

## Amendments can't be left out of a renewal

`AssetAction` and `AssetStatePeriod` have no status field, so
if history loaded by an integration gives the wrong default start, pass both dates [inferred].
