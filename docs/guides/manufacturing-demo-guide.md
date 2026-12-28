# Manufacturing Demo Guide in Pictures

What the presenter sees at the main steps of the Badger manufacturing demo, one picture at a time.

**This page does not replace the runbooks.** The steps are in the [runbooks](manufacturing-demo-runbooks.md); the link above each picture
opens the step it belongs to. Not every step has a picture.

**Where the pictures are from.** One scratch org that the build harness had just built from nothing with the profile
`ent-badger`, at commit `83d431446` (release 264), walked as the build's administrator on 2026-12-27. **Guide Me** is the exception: that build still offered the two
QuantumBit scripts, which were switched off for the picture, because a manufacturing build no longer has them. Your org shows other
dates and record numbers, and your own names for quotes and opportunities. **The parts and the price of a configured generator
vary** from one generator to the next: do not expect the figures in those pictures. **A picture newer than the walk** says so in its caption.

| Part | Runbook |
|---|---|
| [Sales agreement](#sales-agreement) | [steps](manufacturing-sales-agreement-runbook.md) |
| [Service contract and invoice](#service-contract-and-invoice) | [steps](manufacturing-service-contract-runbook.md) |
| [Product configurator](#product-configurator) | [steps](manufacturing-configurator-runbook.md) |
| [Guided selling](#guided-selling) | [steps](manufacturing-guided-selling-runbook.md) |
| [Forecast and rebates](#forecast-and-rebates) | [steps](manufacturing-forecast-and-rebates-runbook.md) |
| [Documents](#documents) | [steps](manufacturing-documents-runbook.md) |

## Sales agreement

A quote for parts becomes a sales agreement, and the agreement makes an order. Part 4 is a variant: a second agreement also keeps a discounted price as a contract, and a new quote uses that price. Steps: [runbook](manufacturing-sales-agreement-runbook.md).

**[Step 1.1](manufacturing-sales-agreement-runbook.md#step-1-1)**: The page stays on the account; the link in the green message opens the new opportunity. The opportunity in this picture is not the one in the next pictures.

![Account Infinitech with a green message that links to the opportunity just created](manufacturing/img/sales-agreement/1.1-new-opportunity-link.png)

**[Step 1.2](manufacturing-sales-agreement-runbook.md#step-1-2)**: The new quote is in the opportunity's Quotes list, on the right.

![Opportunity page with one quote in its Quotes list](manufacturing/img/sales-agreement/1.2-quote-in-list.png)

**[Step 1.4](manufacturing-sales-agreement-runbook.md#step-1-4)**: The Dirt Bucket at USD 700, with the quantity set to 2 before **Add**.

![Browse Catalogs with the Dirt Bucket found and quantity 2](manufacturing/img/sales-agreement/1.4-search-set-quantity.png)

**[Step 1.4](manufacturing-sales-agreement-runbook.md#step-1-4)**: Three products and a grand total of USD 7,950.

![Quote with three lines and a grand total of USD 7,950](manufacturing/img/sales-agreement/1.4-priced-quote.png)

**[Step 2.1](manufacturing-sales-agreement-runbook.md#step-2-1)**: **Create Sales Agreement** is in the arrow menu beside the buttons.

![Open arrow menu of the quote with Create Sales Agreement in it](manufacturing/img/sales-agreement/2.1-create-sales-agreement-menu.png)

**[Step 2.2](manufacturing-sales-agreement-runbook.md#step-2-2)**: Monthly, with **Schedule Count** 3. **Create Pricing Contract** is not ticked here.

![Create Sales Agreement form with Schedule Count 3](manufacturing/img/sales-agreement/2.2-schedule-count-three.png)

**[Step 2.2](manufacturing-sales-agreement-runbook.md#step-2-2)**: The draft agreement: each product's quantity spread over three months, 7,950 in all.

![Draft sales agreement, Agreement Terms tab, three products over three months](manufacturing/img/sales-agreement/2.2-agreement-terms.png)

**[Step 3.2](manufacturing-sales-agreement-runbook.md#step-3-2)**: The first month's quantities, 1, 1 and 2, all ticked.

![Create Order with three products ticked and planned quantities 1, 1 and 2](manufacturing/img/sales-agreement/3.2-products-ticked.png)

**[Step 3.2](manufacturing-sales-agreement-runbook.md#step-3-2)**: The draft order of USD 3,200. It starts on the day after you make it.

![Draft order with three lines and an amount of USD 3,200](manufacturing/img/sales-agreement/3.2-first-month-order.png)

**[Step 4.2](manufacturing-sales-agreement-runbook.md#step-4-2)**: 10 and **Discount (Percentage)** in the cell under **Adjustment Type**.

![Quote line for Extended Warranty with a 10 percent discount being entered](manufacturing/img/sales-agreement/4.2-enter-discount.png)

**[Step 4.2](manufacturing-sales-agreement-runbook.md#step-4-2)**: After a click outside the cell, the net unit price is 900 and **Save** is below the lines. The grand total follows when you save.

![Quote line with 10.00% and net unit price 900, and a Save button below the lines](manufacturing/img/sales-agreement/4.2-save-appears-below-lines.png)

**[Step 4.3](manufacturing-sales-agreement-runbook.md#step-4-3)**: With **Create Pricing Contract** ticked, the line under it says that every contract price ends with the sales agreement at the latest.

![Create Sales Agreement form with Create Pricing Contract ticked and a note under it](manufacturing/img/sales-agreement/4.3-contract-prices-end-note.png)

**[Step 4.4](manufacturing-sales-agreement-runbook.md#step-4-4)**: **Net Unit Price** selected. Do not close this dialog; choose **Create**.

![Choice between Net Unit Price, Discount and None for the contract's prices](manufacturing/img/sales-agreement/4.4-contract-price-choice.png)

**[Step 4.4](manufacturing-sales-agreement-runbook.md#step-4-4)**: The agreement of USD 1,800, with the draft contract on its Related tab.

![Draft sales agreement, Related tab, with one draft contract](manufacturing/img/sales-agreement/4.4-draft-contract-on-agreement.png)

**[Activate the contract, step 2](manufacturing-sales-agreement-runbook.md#step-activate-2)**: The contract is Activated, runs one year, and names its source quote and sales agreement.

![Activated contract with a term of 12 months, its source quote and its sales agreement](manufacturing/img/sales-agreement/4-activate-2-contract-activated.png)

**[Quote from the contract, step 1](manufacturing-sales-agreement-runbook.md#step-contract-quote-1)**: A quote from the contract: Extended Warranty at 900, with a list price of 1,000 (cut off in the picture).

![Quote made from the contract with one Extended Warranty line and a grand total of USD 900](manufacturing/img/sales-agreement/4-quote-1-price-900-list-1000.png)

**[Order more than one year, step 2](manufacturing-sales-agreement-runbook.md#step-order-2)**: One product with a radio button, and **Number of Terms** 3.

![Create Order with Extended Warranty selected and Number of Terms 3](manufacturing/img/sales-agreement/4-order-2-three-terms.png)

**[Order more than one year, step 2](manufacturing-sales-agreement-runbook.md#step-order-2)**: The draft order of USD 2,700: one unit at 900 a year for three years.

![Draft order with one Extended Warranty line and an amount of USD 2,700](manufacturing/img/sales-agreement/4-order-2-draft-order-2700.png)

## Service contract and invoice

Sell a machine, sell the service contract that covers it, create the contract in one of two ways, then preview and post the invoices. Steps: [runbook](manufacturing-service-contract-runbook.md).

**[Step 1.2](manufacturing-service-contract-runbook.md#step-1-2)**: The loader and its three parts, USD 44,400. The tires and the first year of warranty are free.

![Quote with the 414LP KAA Skid Steer Loader and three parts, USD 44,400](manufacturing/img/service-contract/1.2-loader-quote.png)

**[Step 1.3](manufacturing-service-contract-runbook.md#step-1-3)**: **Create Single Order** selected, then **Finish**.

![Create Order dialog with Create Single Order selected](manufacturing/img/service-contract/1.3-create-single-order.png)

**[Step 1.4](manufacturing-service-contract-runbook.md#step-1-4)**: The loader's order, Activated, USD 44,400.

![Activated order with four lines, USD 44,400](manufacturing/img/service-contract/1.4-order-activated.png)

**[Step 2.2](manufacturing-service-contract-runbook.md#step-2-2)**: The last of the three screens: **Service Contract** ticked, with what it includes.

![Create Service Contract Quote with the product Service Contract ticked](manufacturing/img/service-contract/2.2-choose-service-contract.png)

**[Step 2.2](manufacturing-service-contract-runbook.md#step-2-2)**: Five lines and USD 15,250. The start date is ten days after the day you make the quote.

![Service contract quote with five lines and a grand total of USD 15,250](manufacturing/img/service-contract/2.2-service-contract-quote.png)

**[From the quote, step 1](manufacturing-service-contract-runbook.md#step-quote-1)**: The form is filled in from the quote; choose **Next**.

![Create Service Contract form with account, contact, name and dates filled in](manufacturing/img/service-contract/3-quote-1-create-service-contract.png)

**[From the quote, step 2](manufacturing-service-contract-runbook.md#step-quote-2)**: The new contract in the **Service Contracts** list on the quote's **Related** tab. It is Inactive until its start date.

![Related tab of the quote with one service contract in the Service Contracts list](manufacturing/img/service-contract/3-quote-2-service-contract-in-list.png)

**[From the quote, step 2](manufacturing-service-contract-runbook.md#step-quote-2)**: The contract's one line: 15,000, and the loader under Covered Asset.

![Contract line item of USD 15,000 with the loader as covered asset](manufacturing/img/service-contract/3-quote-2-line-names-loader.png)

**[From the order's fulfillment, step 2](manufacturing-service-contract-runbook.md#step-order-2)**: **View Orchestration Plan** on the **Fulfillment** tab.

![Fulfillment tab of the activated order with the button View Orchestration Plan](manufacturing/img/service-contract/3-order-2-view-orchestration-plan.png)

**[From the order's fulfillment, step 2](manufacturing-service-contract-runbook.md#step-order-2)**: Five steps, two of them Completed. The last card is cut off at the right; **Zoom Out** brings it in.

![Fulfillment plan with five steps, two of them completed](manufacturing/img/service-contract/3-order-2-five-steps.png)

**[From the order's fulfillment, step 3](manufacturing-service-contract-runbook.md#step-order-3)**: The card **Work Order Completed** selected, and **Complete** in its arrow menu.

![Fulfillment plan with the arrow menu of Work Order Completed open](manufacturing/img/service-contract/3-order-3-complete-work-order.png)

**[From the order's fulfillment, step 4](manufacturing-service-contract-runbook.md#step-order-4)**: The last card is now In Progress. Choose **Launch Flow**, the second entry in its arrow menu, not **Complete**.

![Fulfillment plan with the arrow menu of Create Service Contract open](manufacturing/img/service-contract/3-order-4-launch-flow-menu.png)

**[From the order's fulfillment, step 4](manufacturing-service-contract-runbook.md#step-order-4)**: Back on the plan, **Create Service Contract** is Completed. **Review IoT Report** stays open; the demo does not need it.

![Fulfillment plan with the step Create Service Contract completed](manufacturing/img/service-contract/3-order-4-plan-step-completed.png)

**[From the order's fulfillment, step 4](manufacturing-service-contract-runbook.md#step-order-4)**: The contract's **Related** tab, with its line and its four entitlements. They are Inactive until their start date. This picture was taken after the walk: the list is newer than that build.

![Service contract with one contract line and four entitlements](manufacturing/img/service-contract/3-order-4-entitlements-on-contract.png)

**[Step 4.1](manufacturing-service-contract-runbook.md#step-4-1)**: Preview at the contract's start: 275, the visit and its tax.

![Preview Invoices dialog with a total of $275.00](manufacturing/img/service-contract/4.1-preview-275.png)

**[Step 4.2](manufacturing-service-contract-runbook.md#step-4-2)**: Preview one year later: 16,775, now with the service contract itself.

![Preview Invoices dialog with a total of $16,775.00](manufacturing/img/service-contract/4.2-preview-16775.png)

**[Step 4.3](manufacturing-service-contract-runbook.md#step-4-3)**: Both dates stay on today; only **Status** changes, to **Posted**.

![Generate Invoices dialog with the status Posted](manufacturing/img/service-contract/4.3-generate-invoices-posted.png)

**[Step 4.3](manufacturing-service-contract-runbook.md#step-4-3)**: The invoice on the account's **Billing** tab, in the **Invoices** list below Settlements & Adjustments. Settlements & Adjustments shows the dates one day early to a user west of UTC, as here.

![Billing tab of the account with one posted invoice of USD 48,840](manufacturing/img/service-contract/4.3-invoice-on-account-billing-tab.png)

**[Step 4.3](manufacturing-service-contract-runbook.md#step-4-3)**: The posted invoice: 44,400 plus 4,440 tax, 48,840 in all.

![Posted invoice of USD 48,840](manufacturing/img/service-contract/4.3-posted-invoice-48840.png)

## Product configurator

A choice on a fuel cell adds the parts it needs, a generator refuses a voltage that its standard does not cover, and a second generator brings a switchgear. Steps: [runbook](manufacturing-configurator-runbook.md).

**[Step 1.2](manufacturing-configurator-runbook.md#step-1-2)**: **Configure** in the arrow menu at the end of the line.

![Quote with one fuel cell line and its arrow menu open](manufacturing/img/configurator/1.2-configure-on-line.png)

**[Step 1.2](manufacturing-configurator-runbook.md#step-1-2)**: The start: no certificate, hydrogen, no parts, 2,390.

![Configurator for the fuel cell without a certificate, total $2,390.00](manufacturing/img/configurator/1.2-fuel-cell-uncertified.png)

**[Step 1.3](manufacturing-configurator-runbook.md#step-1-3)**: UL2200 adds three parts, 3,990 in all. **Info** holds the message; the two warnings are expected.

![Configurator with certificate UL2200, three added parts and a total of $3,990.00](manufacturing/img/configurator/1.3-ul2200-equipment.png)

**[Step 1.4](manufacturing-configurator-runbook.md#step-1-4)**: UL2200 & CSA C22.2: the monitoring module is gone, 3,370.

![Configurator with certificate UL2200 and CSA C22.2, two added parts and a total of $3,370.00](manufacturing/img/configurator/1.4-ul2200-and-csa.png)

**[Step 1.6](manufacturing-configurator-runbook.md#step-1-6)**: Ammonia: two other parts, 5,520, and **Certificate** is greyed out.

![Configurator with fuel type Ammonia, two added parts and a total of $5,520.00](manufacturing/img/configurator/1.6-ammonia.png)

**[Step 1.7](manufacturing-configurator-runbook.md#step-1-7)**: Back on the quote: the fuel cell and its two parts, 5,520.

![Quote with the fuel cell and two parts, USD 5,520](manufacturing/img/configurator/1.7-saved-on-quote.png)

**[Step 2.2](manufacturing-configurator-runbook.md#step-2-2)**: The voltage connection follows **FB_Voltage**. The alternator is further down in the Summary. The parts and the total can differ on your org.

![Configurator for the generator set with voltage 277/480](manufacturing/img/configurator/2.2-voltage-277-480.png)

**[Step 2.4](manufacturing-configurator-runbook.md#step-2-4)**: The error about 600 volts at the top, and **Save & Exit** greyed out.

![Configurator with the error that UL 2200 covers 600 volts or less](manufacturing/img/configurator/2.4-ul-2200-error.png)

**[Step 3.1](manufacturing-configurator-runbook.md#step-3-1)**: Two generator lines and one switchgear that nobody chose. The number of lines and the total can differ on your org.

![Quote with two generator sets and one paralleling switchgear](manufacturing/img/configurator/3.1-two-generators-one-switchgear.png)

## Guided selling

A few answers lead to the products that fit. Steps: [runbook](manufacturing-guided-selling-runbook.md).

**[Find a chemical, step 2](manufacturing-guided-selling-runbook.md#step-chemical-2)**: **Chemicals Guided Selling** selected, then **Start**. A build that also has the QuantumBit data shows two more cards.

![Guide Me with two cards and Chemicals Guided Selling selected](manufacturing/img/guided-selling/chemical-2-guide-me-scripts.png)

**[Find a chemical, step 3](manufacturing-guided-selling-runbook.md#step-chemical-3)**: The three questions answered; **Next** is below them.

![Chemical questions answered with Electronics, Component Encapsulation, Durable and High-Strength](manufacturing/img/guided-selling/chemical-3-answers.png)

**[Find a chemical, step 3](manufacturing-guided-selling-runbook.md#step-chemical-3)**: The two Epoxy Resins and nothing else. The answers are above the list.

![Two Epoxy Resins recommended from Chemicals Guided Selling](manufacturing/img/guided-selling/chemical-3-epoxy-resins.png)

**[Find a generator, step 3](manufacturing-guided-selling-runbook.md#step-generator-3)**: One answer is enough: **Prime Power (PRP)**. Scroll down for **Next**.

![Power management questions with Prime Power (PRP) chosen](manufacturing/img/guided-selling/generator-3-answer.png)

**[Find a generator, step 3](manufacturing-guided-selling-runbook.md#step-generator-3)**: The FESBA Generator Set.

![FESBA Generator Set recommended from Power Management Guided Selling](manufacturing/img/guided-selling/generator-3-fesba-generator-set.png)

## Forecast and rebates

The account forecast by product and quarter, then what a rebate program counts for a customer. Steps: [runbook](manufacturing-forecast-and-rebates-runbook.md).

**[Account forecast, step 1](manufacturing-forecast-and-rebates-runbook.md#step-forecast-1)**: The grid opens on the current quarter. Sulfuric Acid is first: 3,690,800 in the total column, which the page calls Aggregate.

![Acme Forecast grid from the current quarter on](manufacturing/img/forecast-and-rebates/forecast-1-acme-forecast.png)

**[Account forecast, step 3](manufacturing-forecast-and-rebates-runbook.md#step-forecast-3)**: With **Show All Periods** ticked, the grid starts at the first of 20 quarters; the total stays the same.

![Acme Forecast grid with Show All Periods ticked](manufacturing/img/forecast-and-rebates/forecast-3-show-all-periods.png)

**[Show the rebate on a quote, step 1](manufacturing-forecast-and-rebates-runbook.md#step-rebates-1)**: The program, Active from 2025 to 2030, in the **Rebates** app.

![Global Incentive Program in the Rebates app](manufacturing/img/forecast-and-rebates/rebates-1-global-incentive-program.png)

**[Show the rebate on a quote, step 3](manufacturing-forecast-and-rebates-runbook.md#step-rebates-3)**: 25 units, 3 tiers crossed, $250.00.

![Incentives tab of a quote with 25 units and $250.00](manufacturing/img/forecast-and-rebates/rebates-3-vol-qty-250.png)

**[Add up what a member has bought, step 3](manufacturing-forecast-and-rebates-runbook.md#step-add-up-3)**: The same quote with 10 units stored for the quarter: 35 units, $350.00.

![Incentives tab of the same quote with 35 units and $350.00](manufacturing/img/forecast-and-rebates/add-up-3-card-35-units-350.png)

## Documents

A sales proposal from a quote, and a price contract from a contract. Steps: [runbook](manufacturing-documents-runbook.md).

**[Sales proposal, step 2](manufacturing-documents-runbook.md#step-proposal-2)**: The template `RLM_MFG_Sales_Proposal_Document` chosen. The name above it was typed; the form offers one of its own.

![Create Proposal form with the manufacturing sales proposal template](manufacturing/img/documents/proposal-2-choose-template.png)

**[Sales proposal, step 3](manufacturing-documents-runbook.md#step-proposal-3)**: The Badger logo, the three products and $7,950.00.

![Preview of the sales proposal with three products and $7,950.00](manufacturing/img/documents/proposal-3-preview.png)

**[Sales proposal, step 3](manufacturing-documents-runbook.md#step-proposal-3)**: The Word file and the PDF under **Notes & Attachments**, at the bottom of the quote's **Related** tab.

![Related tab of the quote with a Word file and a PDF](manufacturing/img/documents/proposal-3-word-and-pdf-on-quote.png)

**[Price contract, step 4](manufacturing-documents-runbook.md#step-contract-4)**: The price table with one row: Extended Warranty, one year, $900.00.

![Price contract PDF with one row in its price table](manufacturing/img/documents/contract-4-price-table-900.png)

**[Price contract, step 4](manufacturing-documents-runbook.md#step-contract-4)**: The Word file and the PDF under **Notes & Attachments**, at the bottom of the contract's **Related** tab. This picture was taken after the walk: the list is newer than that build.

![Notes & Attachments on the contract with one Word file and one PDF](manufacturing/img/documents/contract-4-word-and-pdf-on-contract.png)
