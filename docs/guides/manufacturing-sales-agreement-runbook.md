# Manufacturing Runbook: Sales Agreement

A customer commits to buy parts over several months. The quote becomes a sales agreement, and orders are made from it.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md). The figures below assume these
products and quantities and an untouched build.

## 1. Quote the parts

1. <a id="step-1-1"></a>Open the account **Infinitech**, choose **New Opportunity**, fill it in and save. The page stays on the account; the
   green message has a link to the new opportunity.
2. <a id="step-1-2"></a>On the opportunity, choose **New Quote**, name it and save. The page stays on the opportunity; the quote is in its Quotes
   list.
3. Open the quote and choose **Browse Catalogs**. If it asks for a price book, keep Standard Price Book
   and save.
4. <a id="step-1-4"></a>Search for each product, set the quantity, choose **Add**, then **Close**.

| Product | Quantity | Unit price | Total |
|---|---|---|---|
| Dirt Bucket | 2 | 700 | 1,400 |
| General Purpose Bucket | 3 | 600 | 1,800 |
| Heavy Duty Tires | 5 | 950 | 4,750 |

**Expect** a grand total of USD 7,950.

## 2. Create the sales agreement

1. <a id="step-2-1"></a>On the quote, open the arrow menu beside the buttons and choose **Create Sales Agreement**.
2. <a id="step-2-2"></a>Set **Schedule Count** to 3, keep Monthly, and choose **Next**.

**Expect** a draft agreement, open on its Agreement Terms tab: three products over three months, 7,950 in all. Each quantity
is spread over the months: 2 buckets are 1, 1, 0.

3. Choose **Activate**. It asks nothing. **Expect** the status Activated; refresh the page if the button is still there.

## 3. Order the first month

1. On the agreement, choose **Create Order**. Keep the date it offers, which is tomorrow, and choose **Next**.
2. <a id="step-3-2"></a>Tick the products and choose **Next**.

**Expect** a draft order that starts tomorrow, with quantities 1, 1 and 2: USD 3,200.

## 4. Variant: keep the prices as a contract

1. Make a second quote. In **Browse Catalogs**, change the catalog to **Service Contracts** and add **Extended Warranty**,
   quantity 2, at 1,000 a year.
2. <a id="step-4-2"></a>Give a discount, so that the contract's price differs from the list price. On the quote line, double-click the cell under
   **Adjustment Type**, enter 10 and choose **Discount (Percentage)**. Click outside the cell; only then does
   **Save** appear below the lines. Choose it.
   **Expect** a net unit price of 900 and a total of 1,800.
3. <a id="step-4-3"></a>Choose **Create Sales Agreement**, keep **Schedule Count** at 12, tick **Create Pricing Contract**, then choose **Next**.
   **Expect** a line under the tick box: every contract price ends with the sales agreement at the latest.
4. <a id="step-4-4"></a>On the screen about contract prices, select **Net Unit Price**, choose **Create**, and **Create** again.

**Expect** an agreement of 1,800 and a draft contract that names the agreement and holds one price: Extended Warranty at
900 for one year.

> **Do not close the dialog on the contract prices screen.** Doing so left a draft agreement with no products behind
> [Measured: 2026-12-26, 264, ent-mfg harness build, once]. Delete it if that happens.

> **Ticking Create Pricing Contract changes Start Date** to the day the contract starts, and replaces a date you typed before.
> That day is the current day in UTC (GMT), or the first start date of a quote line if that is earlier. UTC's day can be
> your tomorrow, on an evening in America, or your yesterday, early on a morning in Asia. To start the agreement earlier,
> type the date after you tick the box. Clearing the box brings back your own current day.

> **If the first screen refuses the dates,** no agreement and no contract has been saved. With a pricing contract, the
> agreement must start on the day the contract starts or before it, and must not end before a quote line starts. A line
> without a start date counts as starting on the current day in UTC. The rules are the same whichever price option you
> choose on the next screen, **None** included.

**A quote can make one pricing contract.** A second time, the agreement is made and its contract is not; the screen says so.

### Activate the contract

1. Open the contract. On the Details tab set **Contract Term (months)** to 12 and save. **Expect** an end date one year after
   the start.
2. <a id="step-activate-2"></a>Choose **Activate**, and **Activate** again.

**Expect** the status Activated. The activation also refreshes the pricing tables, which took under a minute. Until they are
refreshed, a quote from the contract gets the list price.

> **If the term or the activation is refused, clear the term and activate.** A contract with a term may not end after its
> agreement, nor before its prices. A term is in whole months from the contract's start, so sometimes none fits: on a weekly
> agreement, on a one-time agreement that does not end on a whole month, or when the contract starts later than the
> agreement. A contract without a term can be activated with the **Activate** button, but not from the status path, which asks
> for a term. It has no end date, and the
> [price contract document](manufacturing-documents-runbook.md#price-contract) prints none. Clear the term in the Revenue
> Cloud app: the platform's own contract page, which the Sales app shows, does not save an empty term
> [Measured: 2026-12-27, 264, ent-mfg scratch].

> **A price made this way ends with the sales agreement at the latest.** A price that would run longer, or has no end, ends on the
> agreement's last day: a one-time or evergreen price, or a three-year term on a 12-month agreement. The quote line keeps
> its own term. An agreement that you make from an existing contract does not change the prices of that contract. **Create
> Sales Agreement** ends the prices once, when it makes the contract. It does not change them when the agreement's end changes
> later, and it does not check a price that you add later.

### Quote from the contract

1. <a id="step-contract-quote-1"></a>On the contract, choose **New Quote**, name it, then choose **Next** twice. On a draft contract the action is in the arrow
   menu.

**Expect** a quote with one line, Extended Warranty at the contract's 900 beside a list price of 1,000, for one year.

### Order more than one year

1. Activate the agreement, then choose **Create Order** and **Next**. With one product, the list shows a radio button.
2. <a id="step-order-2"></a>Select the product, set **Number of Terms** to 3 and choose **Next**. A value of 0, 1.5 or 1,201 is refused: "Enter a
   whole number from 1 to 1,200."

**Expect** a draft order of 2,700 that runs for three years: one unit at 900 a year.

## Good to know

- **A quote may hold the same product twice,** for example at two prices. Each line becomes its own product on the
  agreement. Actual quantities are then wrong: each of the two rows showed the full ordered quantity
  [Measured: 2026-12-25, 264, ent-mfg scratch].
- **Actual quantities do not appear when an order is activated.** The agreement has a button for them, **Recalculate
  Actuals**, above its terms. This runbook does not use it.
- **A ramped quote loses its ramp.** Set the planned quantities by month on the agreement instead
  [Measured: 2026-12-25, 264, ent-mfg scratch].
- **A quote line with no price is refused,** and the message names the line [Measured: 2026-12-25, 264, ent-mfg scratch].
- **Deleting a line on a quote** takes effect only when you choose **Save** below the lines.
