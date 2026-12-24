# Asset Lifecycle Changes — Amending and renewing against a contract

> Sub-file of `skills/asset-lifecycle-changes/SKILL.md`. Read it before calling `initiateAmendment` or
> `initiateRenewal` with a contract id, or when one of their errors needs explaining.

All [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build] unless tagged otherwise. Calls were made over REST to
`/services/data/v68.0/actions/standard/<action>`; the `INVALID_ARGUMENT_TYPE` case in Inputs was also run from Apex, and the rest of the errors were not.

## Inputs

- Pass ids as strings. From Apex, an `Id`-typed value for `amendContractId` is refused with
  `INVALID_ARGUMENT_TYPE` ("Unexpected data type for amendContractId: expected String"); `String.valueOf(id)` works.
- `amendContractId` scopes an amendment to a contract and `renewContractId` does the same for a renewal; each set
  `Quote.ContractId` to that contract on the quote the call created. A renewal without `renewContractId` left
  `Quote.ContractId` null; an amendment without `amendContractId` was not read back on this build, so the
  statements about amendment quotes in [`verification.md`](verification.md) and
  [`change-policy-mapping.md`](change-policy-mapping.md) are for that case. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
- `quantityChange` is required for a quantity amendment ("Missing required input parameter: quantityChange").
- Dates are `yyyy-MM-dd'T'HH:mm:ss`. A bare date string is refused (below); a Flow Date variable passed to the standard action was accepted [Measured: 2026-12-24, 264, entr1_1208 org].
- All assets in one request must belong to one account. A parent account's asset and a child account's asset together
  were refused ("all assets in the request aren't related to the same account"), and `amendOpportunityId` from the parent account was refused for
  the child's assets. For an account hierarchy run one request per account and group the quotes with a field or with opportunities on each
  child account, or transfer the assets to one account first [Measured: 2026-12-13, 264.15.3, ent-r1 harness build; amend only]. Renew and cancel run the
  same check [Platform behaviour, traced].
- A contract id the asset does not belong to is refused for both actions; the asset must hold an Asset Contract
  Relationship to it. The rule covers amend, renew and cancel, and is skipped when the contract id is blank or for a
  transfer [Platform behaviour, traced].

## Errors

| Input | `statusCode` | Message |
|---|---|---|
| `amendContractId` or `renewContractId` of a contract the asset does not belong to | `INVALID_INPUT` | "Asset <id> doesn't belong to <contractId>" |
| `amendStartDate` as `2026-12-19` | `INVALID_DATE_FORMAT` | "Provide a valid Start Date in yyyy-MM-dd'T'HH:mm:ss format." |
| `amendStartDate` before the asset's lifecycle start, or after its lifecycle end | `INVALID_API_INPUT` | "We couldn't amend the asset. Specify an amendment date on or after the Lifecycle Start Date and before the Lifecycle End Date." |
| The same asset id twice in `amendAssetIds` | `INVALID_API_INPUT` | "Couldn't complete your request because it included duplicate assets." |
| `amendOpportunityId` the caller cannot read | `INSUFFICIENT_ACCESS` | "You don't have access to the specified Opportunity." |

The date window, on an asset with lifecycle 2026-12-18T00:00:00 to 2027-12-17T23:59:59: a start date equal to the
lifecycle start was accepted; 2027-12-17T23:59:59 and 2027-12-17T00:00:00 passed the window check (later dates on this
asset then failed on an unrelated `NUMBER_OUTSIDE_VALID_RANGE` for Margin); 2027-12-18T00:00:00, the next day at 00:00:00 and one second after the
23:59:59 end, was refused with the window message, as was 2026-12-17T00:00:00 earlier. The start is therefore inclusive, and
the bound after the end is refused. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]

The refusal of a plain date was first measured on 264.15.3 ([`lifecycle-recipes.md`](lifecycle-recipes.md),
[`prices-renewals-credits.md`](prices-renewals-credits.md)), and the refusal of a date before the start in
[`lifecycle-recipes.md`](lifecycle-recipes.md); the
table re-measures them on 264.15.6, and the date after the end is measured on 264.15.6 only.

Renewal term errors are in [`renewal-asset-creation`](../../renewal-asset-creation/SKILL.md) (rule 6).
