# Cost Books

> Sub-file of `skills/pricing-setup/SKILL.md`. Release 264 / API v68.0. Sources:
> `ind.pricing_define_costs_in_cost_books.htm`, `ind.pricing_price_books_and_cost_books.htm`,
> `ind.pricing_calculate_margin_by_using_a_standard_cost_book.htm`;
> `datasets/sfdmu/qb/en-US/qb-pricing/README.md`, `skills/pricing-wiring/SKILL.md`. Not live-verified except
> where tagged [Measured] (2026-11-11 and 2026-11-30, fresh 264 scratch orgs; 2026-12-24, a used 264 Enterprise scratch build).

A cost book records what a product costs you; each cost book entry is a cost factor stored against a
product record. It is optional and independent of selling price.

## When you need it

- Track internal cost per product for margin analysis. [Help]
- Feed a cost-based List Price step and a margin calculation in a custom or shipped procedure. [Repo]

## Contradiction (Help vs repo)

[Help] states: cost book entries are for tracking only; Salesforce Pricing does not pull them into quote lines,
does not calculate margins or markups from them, and they cannot be referenced directly in pricing procedures.
[Repo] The shipped default procedure runs a [List Price](../../pricing-procedures/references/elements/list-price.md) step on the
Cost Book Entries decision table (output `ItemUnitCost__std`), then a List Group computes cost and margin
(`../../pricing-procedures/references/elements/list-group-and-list-operation.md`). Reading: no out-of-box margin is computed
for you and no direct reference exists, but a decision table over the cost entries, read by List Price, works.
Since 264 Help also carries an illustrative worked example of that custom wiring, which says it is not a packaged feature or a supported
configuration path: custom cost and margin fields on the quote line, context attributes and mapping for the cost, a decision table
that looks up the cost, and a procedure lookup element [Help: ind.pricing_calculate_margin_by_using_a_standard_cost_book.htm]. It computes margin in a formula
field, where the repo computes it in the procedure. Treat cost-based pricing as custom wiring, not a
supported-by-default feature: the default pricing usage type has no cost book element and the runtime reads no
cost book entries itself, only the decision table over them. [Platform behaviour, traced]

## Set it up

Permission: Salesforce Pricing Design Time User. [Help]

1. App Launcher > search **Cost Books** [inferred: the list was opened by its address, not by searching] > New. Help's path is App Launcher > Price Management > Cost Books > New [Help], but that app had no Cost Books tab [Measured: 2026-12-24, 264, used Enterprise scratch build]. Name, validity date range, optionally mark as default. Save. [Help] The form requires Effective From [Measured: 2026-12-24, 264, used Enterprise scratch build].
2. From the cost book: Related tab > Cost Book Entry > New. Product (each cost factor is a product record), cost, cost currency, date range, optional description. Save. [Help]
3. Optional: link the book to a price book via the Cost Book field on the price book layout ([price-books.md](./price-books.md#set-it-up)).
4. For pricing to read it: a decision table over `CostBookEntry`, mapped to the pricing recipe, then refreshed (below).

Creating an entry from the cost book record pre-fills the book; from the Cost Book Entry tab you must pick the book. [Help]

## Fields and rules

| UI label | API name | Rules |
|---|---|---|
| Cost Book | `CostBook` (`Name`, `IsDefault`, `EffectiveFrom`, `EffectiveTo`) | Optional default flag [Help, ERD] |
| Cost Book Entry | `CostBookEntry` (`CostBookId`, `ProductId`, `Cost`, `CurrencyIsoCode` (multicurrency orgs only), `EffectiveFrom`, `EffectiveTo`, `Description`) | `Cost` is the cost price |
| Price book link | `Pricebook2.CostBookId` | Load the cost book first when bulk loading [Repo] |

## How pricing uses it

- Not read by default tables; requires a decision table on `CostBookEntry` (shipped `RLM_CostBookEntries`, mapped to `NGPDefaultRecipe` as a recipe table mapping). [Repo: ../../pricing-wiring/SKILL.md]
- The cost step reads the `RLM_CostBookEntries` decision table, the indirect route described above.
  It populated `ItemUnitCost__std` (231.28) and cost and margin followed. A product with no entry
  priced Completed with blank cost and margin and no error. This confirms the indirect route and does
  not contradict Help's "cannot be referenced directly".
  [Measured: 2026-11-30, 264, fresh scratch build]
- The List Price step outputs the cost to a cost variable (`ItemUnitCost__std` in the shipped default procedure), not to `ListPrice`. [Repo]
- The shipped Cost Book Entries table has only two inputs, `ProductId` and `CurrencyIsoCode` [Repo:
  unpackaged/pre/5_decisiontables/RLM_CostBookEntries.decisionTable-meta.xml; the cost step
  Getunitcostfromcostbook also passes Quantity, which the table doesn't read]. [Measured: 2026-11-11, 264, scratch] So the lookup has
  **no book and no date filter**: an entry in a non-default cost book priced, and `EffectiveFrom` and `EffectiveTo`
  don't select the entry.
- [Platform behaviour, traced] In the discount lookup path a single-output lookup with several matches raises a duplicate-value error rather than picking a winner (multiple-output lookups resolve candidates by priority). The cost step's path was not separately traced and its mode is unknown, so which of the two a product with several entries gets is not established. So keep one current entry per product and currency across every book the table reads. Retire an old cost by
  editing or deleting its entry, not by closing its date range. To price from one book or by date, add those inputs
  to the table and the step [inferred, not measured].
- The cost is per pricing term; a term line needs the cost formula multiplied by `PricingTermCount`
  ([examples/cost-and-margin.md](../examples/cost-and-margin.md#term-lines-cost-one-period)).
- Refresh the table after cost changes: [import-export-and-bulk-data.md](./import-export-and-bulk-data.md#after-load-refresh-rule).

## Data and automation

- Objects: `CostBook`, `CostBookEntry`. [Repo] The QuantumBit plan upserts `CostBook` on `Name` and `CostBookEntry` on `CostBook.Name;Product.StockKeepingUnit;CurrencyIsoCode` (the repo build is multicurrency; a single-currency plan drops `CurrencyIsoCode`), one entry per SKU per currency, costs generated below the lowest price. See `datasets/sfdmu/qb/en-US/qb-pricing/README.md`.

## Verify

```bash
sf data query -q "SELECT Id, CostBook.Name, Product.Name, Cost, EffectiveFrom, EffectiveTo FROM CostBookEntry WHERE Product.StockKeepingUnit = '<sku>'" --target-org <sf_alias>
```

The shipped lookup ignores book and dates, so the query spans every book: check that the product has one entry per currency across all of them. Add `CurrencyIsoCode` to the SELECT (and a currency filter) only in a multicurrency org; the field does not exist otherwise.

Simulate with the procedure that has the cost step; the cost variable should equal `Cost`. Check the table is Fresh.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Margin missing or null | No cost entry, or cost table not mapped/refreshed | Query entries; check recipe mapping and freshness |
| Cost appears nowhere on quotes | By design [Help] | Wire a custom procedure step |
| Cost entry has no book | Created from the Cost Book Entry tab | Set the book |
| Line shows an old or another book's cost | More than one entry for the product and currency; the shipped lookup filters on neither book nor date (in the discount lookup path a single-output lookup with several matches raises a duplicate-value error [Platform behaviour, traced]; the cost step's path was not separately traced and its mode is unknown, so which entry wins is not established) | Keep one entry per product and currency; refresh the table |

## Open questions

- Which pricing component type the Cost Book Entries recipe mapping uses in a non-repo org; Help does not describe a predefined cost table.
- What the shipped lookup does when a product has more than one entry for the same currency (two books, or an old and a new date range): a duplicate-value error if the table is single-output, a priority-resolved pick if multiple-output (both traced for the discount lookup path only); which applies, and any measured result, is not established.
- How the decision-table staleness graph relates to cost entries was not traced.
