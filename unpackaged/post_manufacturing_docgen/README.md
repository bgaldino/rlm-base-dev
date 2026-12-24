# Manufacturing Document Templates

Two server-side document templates for the manufacturing (Badger) demo. **No task, flow, flag or package directory deploys this bundle yet**, and no document has been generated from it on Release 264.

| Template | Built from | Extract | Transform |
|---|---|---|---|
| `RLM_MFG_Sales_Proposal_Document` | a quote | `RLMQuoteProposalExtract` (shared) | `RLMQuoteProposalTransform` (shared) |
| `Price_Contract` | a contract and its `ContractItemPrice` rows | `getContract` (here) | `tfContract` (here) |

## What the wiring has to respect

- **Deploy after `post_docgen`.** The proposal uses the two shared data mappers, which ship there. Do not add copies here: a file with the same name would replace the shared mapper for `RLM_Sales_Proposal_Document` too.
- **Activate with `scripts/apex/activateMfgDocgenTemplates.apex`.** The shared `activateDocgenTemplates.apex` only looks at names that start with `RLM_`, so it misses `Price_Contract`. The manufacturing script fails when either template is missing.
- **Binary check:** `fix_document_template_binaries` takes a `templates_dir` option; point it at `documentTemplates` here.

## Logo

The Badger logo is image data inside each `.dt` file (a `.docx` archive), like the logos in the `post_docgen` templates. A Word file cannot name a content asset, so the neutral name `RLM_Brand_Logo` does not reach it. To change the logo, replace the picture in the document's header.

## Before a demo uses the contract

The contract text still has bracketed drafting notes that print as they are: the warranty period (8.1), the governing state (11.1) and the buyer's name in the signature block. The price table prints `DiscountValue` under "Contracted Discount (%)" whatever the `DiscountType`, so an amount discount reads as a percentage.

Check the product name on the first generated contract. `getContract` reads it as `Contract:Items:Item:Name` without querying the item's record first, and the [extract reference](../../skills/document-generation/references/extract-engine-reference.md) says such a path returns nothing. The mapper's own sample data does show product names, so only a run settles it. If the name is blank, add a query on `Product2` for `Contract:Items:ItemId` and read the name from there.
