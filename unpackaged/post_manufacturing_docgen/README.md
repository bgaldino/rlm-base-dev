# Manufacturing Document Templates

Two server-side document templates for the manufacturing (Badger) demo, deployed and activated by steps 9 to 11 of `prepare_manufacturing` when the `mfg_docgen` flag is on. The flag is off by default and needs `docgen`. Keep `clm` on, its default: the price contract has the usage type `Contract_Lifecycle_Management` and was not tried with `clm` off, so the flag check warns.

| Template | Built from | Extract | Transform |
|---|---|---|---|
| `RLM_MFG_Sales_Proposal_Document` | a quote | `RLMQuoteProposalExtract` (shared) | `RLMQuoteProposalTransform` (shared) |
| `RLM_MFG_Price_Contract` | a contract and its `ContractItemPrice` rows | `RLMMFGPriceContractExtract` (here) | `RLMMFGPriceContractTransform` (here) |

The two mappers here start with `RLMMFG`, not `RLM_MFG_` like the other manufacturing components: the platform refuses an underscore in a data mapper's name ("Enter an alphanumeric value with no spaces or underscores.") [Measured: 2026-12-25, 264, scratch, check-only deploy].

## Deploy order

1. **`prepare_docgen`.** It creates the template library and ships the two shared data mappers the proposal uses. Do not add copies here: a file with the same name would replace the shared mapper for `RLM_Sales_Proposal_Document` too.
2. **`deploy_post_manufacturing_docgen`.** Both templates arrive in Draft.
3. **`fix_document_template_binaries`** with `templates_dir` pointed at `documentTemplates` here. On a clean deploy it uploads nothing; a wrong file put on a Draft template was replaced before the activation [Measured: 2026-12-25, 264, scratch org].
4. **`activate_mfg_docgen_templates`.** It fails when either template is missing. The shared `activate_docgen_templates` overlaps with it: it activates the latest version of every template whose name starts with `RLM_`, these two included, so a rerun of `prepare_docgen` acts on them too. Either one leaves the latest version Active.

After you change a `.dt` file, deploy and activate again: the deploy makes a new version in Draft, the old one stays Active until the activation, which archives it. Always activate after a deploy: both templates got a new Draft version from every deploy, changed or not, once their version 1 was archived [Measured: 2026-12-25, 264, scratch org].

## What the price contract prints

- **Dates.** The contract's start date is the "Effective Date" and its end date the "Expiration Date".
- **Row dates.** "Start Date" and "End Date" in the price table come from each `ContractItemPrice` row, so a product with one row per year shows which price holds when. The platform fills an empty row end date with the contract's end date, if the contract has one when the row is made. Otherwise the row has none until something sets it, also when the contract gets a term later [Measured: 2026-12-26, 264, scratch org], and the cell is blank until then. The row fields hold a time too, and the table prints the day in GMT: an end of 11:59 PM in Los Angeles prints as the next day [Measured: 2026-12-25, 264, scratch org].
- **Discounts.** A percent discount prints as `15%`, `12.5%` or `7.125%`, rounded to three decimals (33.333333 prints `33.333%`), and an amount discount as `$25.50` [Measured: 2026-12-25, 264, scratch org]. `RLMMFGPriceContractExtract` reads each price row again, once per `DiscountType`, so that each kind gets its own format. The platform refuses a discount value without a `DiscountType` [Measured: 2026-12-25, 264, scratch org].
- **Unit price.** "Contracted Unit Price" is blank on a discount row, because such a row [carries no `Price`](../../docs/guides/contract-pricing.md#what-a-contract-can-carry). The template computes no price.
- **Currency.** Amounts print with a dollar sign whatever the contract's currency, as in the shared quote templates.
- **One price row, or none.** One row prints as one line under the heading; with none, the table prints its heading row only [Measured: 2026-12-25, 264, scratch org].
- **Buyer's address.** The account's shipping address. The proposal prints the quote's billing address.
- **Product name.** It is looked up on `Product2`. A price row for a product category prints a blank name. Pricing in this repo [does not use such rows](../../docs/guides/contract-pricing.md#known-limits).
- **Not printed.** A row's selling model and its volume tiers. A product priced for two selling models therefore shows two rows with nothing to tell them apart, and a row priced only by tiers shows a name and dates and no value.

The contract text is sample text, including the twelve-month warranty (8.1) and Delaware as the governing state (11.1). Replace it before real use.

## What the proposal prints

The buyer's name comes from the quote's `AccountId`, which is empty on a quote with no opportunity: the name is then blank, on `RLM_Sales_Proposal_Document` too, because both use the same mapper. The expiry date is the quote's `ExpirationDate`. The terms and conditions are sample text too, written for subscriptions. Replace them before real use.

## How to generate

The quote's Create Proposal action runs a flow that lists every Active template with the usage type `Revenue_Lifecycle_Management`. The proposal has it; the price contract has `Contract_Lifecycle_Management`, so it is not listed. The repo ships no button for it. Generate it from the root of a clone:

```bash
python skills/document-generation/scripts/docgen_template_generate.py --record-id <contract id> --template-id <Id of the Active RLM_MFG_Price_Contract version> --target-org <sf_alias_or_username>
```

The build user and the sales rep have generated both documents; for the sales rep they came back empty until the build user had generated once with the same mappers [Measured: 2026-12-25, 264, Enterprise scratch build]. The mappers read with the generating user's field access, and [a field that user cannot read prints blank with no error](../../docs/guides/docgen-setup.md). The sales rep persona that `prepare_personas` creates can read the contract, its `ContractItemPrice` rows and the fields printed here, through its permission set group [Measured: 2026-12-25, 264, scratch org]. Its first document can come out empty until an administrator has generated one with the same data mappers, as with the shared templates; the cause is not known: see [When the first document is empty](../../skills/document-generation/references/quote-line-attributes-and-rep-access.md#when-the-first-document-is-empty).

## Logo

The Badger logo is image data inside each `.dt` file (a `.docx` archive), like the logos in the `post_docgen` templates. A Word file cannot name a content asset, so the neutral name `RLM_Brand_Logo` does not reach it. To change the logo, replace the picture in the document's header.
