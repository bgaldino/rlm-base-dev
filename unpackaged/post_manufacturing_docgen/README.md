# Manufacturing Document Templates

Two server-side document templates for the manufacturing (Badger) demo. **No task, flow, flag or package directory deploys this bundle yet**, and no document has been generated from it on Release 264. It deploys and activates there.

| Template | Built from | Extract | Transform |
|---|---|---|---|
| `RLM_MFG_Sales_Proposal_Document` | a quote | `RLMQuoteProposalExtract` (shared) | `RLMQuoteProposalTransform` (shared) |
| `Price_Contract` | a contract and its `ContractItemPrice` rows | `getContract` (here) | `tfContract` (here) |

## What the wiring has to respect

- **Deploy after `post_docgen`.** The proposal uses the two shared data mappers, which ship there. Do not add copies here: a file with the same name would replace the shared mapper for `RLM_Sales_Proposal_Document` too.
- **Then check the binaries.** `fix_document_template_binaries` takes a `templates_dir` option; point it at `documentTemplates` here. On a clean deploy it uploads nothing. `prepare_docgen` runs it after activation; the task does not read the template's status, and checking first means a wrong file is corrected while the template is still in Draft.
- **Then activate with `scripts/apex/activateMfgDocgenTemplates.apex`.** A deploy leaves both templates in Draft. The shared `activateDocgenTemplates.apex` only looks at names that start with `RLM_`, so it misses `Price_Contract`. The manufacturing script fails when either template is missing.

## Logo

The Badger logo is image data inside each `.dt` file (a `.docx` archive), like the logos in the `post_docgen` templates. A Word file cannot name a content asset, so the neutral name `RLM_Brand_Logo` does not reach it. To change the logo, replace the picture in the document's header.

## Before a demo uses the contract

Two bracketed drafting notes in the contract print as they are: the warranty period (8.1) and the governing state (11.1). The price table prints `DiscountValue` under "Contracted Discount (%)" whatever the `DiscountType`, so an amount discount reads as a percentage. "Contracted Unit Price" prints only `Price`, which a [discount row does not carry](../../docs/guides/contract-pricing.md#what-a-contract-can-carry), so that cell is blank on discount rows. The text also defines the "Effective Date" as the whole date range, start to end.

`getContract` looks up the product name on `Product2` by `ContractItemPrice.ItemId`. A price row for a product category instead of a product prints a blank name. Check the names on the first generated contract.
