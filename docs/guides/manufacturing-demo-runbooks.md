# Manufacturing Demo Runbooks

What to build, who to sign in as, and which runbook shows what, for the Badger
manufacturing demo.

> **Working with a coding agent?** Use the [build-harness](../../skills/build-harness/SKILL.md) skill for the org. Each skill's "Needs" line says what its
> steps ask of your setup, and [setup-tiers](../../skills/setup-tiers/SKILL.md) checks what
> yours has.
>
> Given an org somebody else built? Connect it first:
> [org operations](org-operations.md#connect-an-org-you-were-given).

## Build the org

Build the `ent-badger` profile of the [build harness](build-harness.md#profiles). It turns on every
manufacturing feature:

```bash
python scripts/build_harness/harness.py run --scenario ent-badger --keep-orgs
```

The profile's org lives one day. For a longer one, raise `days` in a copy of the scenarios file
([before the first build](build-harness.md#before-the-first-build)). The dev hub must offer the Manufacturing licenses that the `ent-mfg` shape asks for.

## Before you start

- **Sign in as the build's administrator.** The runbooks were walked as that user. A build gives sellers no access to
  sales agreements; of these runbooks, only guided selling was walked as the build's sales rep.
- **Use the Revenue Cloud app.** In the Sales app the Account and Sales Agreement pages do not have the manufacturing buttons.
- **Use the account Infinitech**, from the sample data, unless a runbook names another.
- **Pick products from the catalog.** A quote's **Browse Catalogs** opens on the catalog Badger Equipment; the list at the
  top right changes it. Some products in the data, such as the part `0155-2341-10` and the GPS tracker subscription, are in
  no catalog, so nobody can find them there.
- **Expect a message about promotions** when you add a product: "Failed to fetch promotions for the products. Promotion rule
  library is missing or not configured." The product is added all the same.

## Which runbook

Do the first two in this order on a new org. Documents uses a quote and a contract from the first; the other two stand alone.

| Runbook | Shows |
|---|---|
| [Sales agreement](manufacturing-sales-agreement-runbook.md) | a quote becomes a sales agreement, the agreement makes orders, and its prices become a contract that a new quote uses |
| [Service contract](manufacturing-service-contract-runbook.md) | sell a machine, sell the service contract for it, create the contract from the quote or from fulfillment, preview and post the invoices |
| [Guided selling](manufacturing-guided-selling-runbook.md) | answer a few questions and get the products that fit |
| [Forecast and rebates](manufacturing-forecast-and-rebates-runbook.md) | the account forecast by product and quarter; a rebate program's totals |
| [Documents](manufacturing-documents-runbook.md) | a branded sales proposal and a price contract |

## Not covered

- **Usage rating.** The manufacturing data has no usage products. See the
  [usage and consumption runbook](usage-consumption-runbook.md) for the QuantumBit ones.
- **A seller's access to sales agreements,** which a build does not give.
- **Moving an org that has an older forecast set:** see
  [the forecast bundle](../../unpackaged/post_manufacturing_aaf/README.md).

## Checked on

The steps in these runbooks were walked in a browser on 2026-12-26, on a scratch org that the harness had just built from
nothing with `ent-badger` (release 264), as its administrator. The rebates card, the Rebates app and the Advanced Forecasts
tab are newer than that org. They were opened the same day on a second new org, built with the same profile plus the
QuantumBit data. Where a runbook says otherwise, it says so at the step.
