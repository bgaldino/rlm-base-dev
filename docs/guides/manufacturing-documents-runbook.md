# Manufacturing Runbook: Documents

Two documents with the Badger logo: a sales proposal for a quote, and a price contract for a contract.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md), and the
[sales agreement runbook](manufacturing-sales-agreement-runbook.md): the proposal uses its first quote, the price contract
the contract of its variant 4. Both documents contain sample legal text; do not use it for a real deal.

## Sales proposal

1. Open the priced quote from the
   [sales agreement runbook](manufacturing-sales-agreement-runbook.md#1-quote-the-parts).
2. <a id="step-proposal-2"></a>Choose **Create Proposal**, pick the template `RLM_MFG_Sales_Proposal_Document`, and choose **Next**. Keep the
   document name it offers, or enter your own: both files get it.
3. <a id="step-proposal-3"></a>Look at the preview and choose **Finish**.

**Expect** the Badger logo, the three products with their quantities and prices, and a total of $7,950.00. The quote now has a
Word file and a PDF, under **Notes & Attachments** at the bottom of its **Related** tab.

**The buyer's name comes from the opportunity's account.** A quote with no opportunity prints no name.

## Price contract

**No button makes this document.** An administrator generates it with a command, from the root of a clone of this repository.

1. Take the contract made in the sales agreement runbook,
   [variant 4](manufacturing-sales-agreement-runbook.md#4-variant-keep-the-prices-as-a-contract). Its Id is in the address
   of its page, after `/Contract/`.
2. Check that it has a term. Without one, the first paragraph reads "an initial term ending on" with no date.
3. Find the template's Id:

   ```bash
   sf data query -q "SELECT Id FROM DocumentTemplate WHERE Name = 'RLM_MFG_Price_Contract' AND IsActive = true" --target-org <sf_alias_or_username>
   ```

4. <a id="step-contract-4"></a>Generate the document:

   ```bash
   python scripts/docgen/docgen_template_generate.py --record-id <contract_id> --template-id <template_id> --org <sf_alias_or_username>
   ```

**Expect** a price table with one row: Extended Warranty, its first and last day, and $900.00. To open the Word
file or the PDF, sign in as the user who ran the command and open **Files** from the App Launcher: both are named
`RLM_MFG_Price_Contract`, and the newest are at the top. The contract's page does not list them.

A contract can hold a price for each year, a percent discount or an amount discount. What each prints is in the
[bundle's README](../../unpackaged/post_manufacturing_docgen/README.md#what-the-price-contract-prints).

**If a sales rep generates the first document in a new org,** it can come out empty: an administrator must generate one
first. See [Document generation setup](docgen-setup.md).
