# Manufacturing Runbook: Sales Agreement

A customer commits to buy parts over several months. The quote becomes a sales agreement, and orders are made from it.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md). The figures below assume these
products and quantities and an untouched build.

## 1. Quote the parts

1. Open the account **Infinitech**, choose **New Opportunity**, fill it in and save.
2. On the opportunity, choose **New Quote**, name it and save. The page stays on the opportunity; the quote is in its Quotes
   list.
3. Open the quote and choose **Browse Catalogs**. The first time it asks for a price book: keep Standard Price Book and save.
4. Search for each product, set the quantity, choose **Add**, then **Close**.

| Product | Quantity | Unit price | Total |
|---|---|---|---|
| Dirt Bucket | 2 | 700 | 1,400 |
| General Purpose Bucket | 3 | 600 | 1,800 |
| Heavy Duty Tires | 5 | 950 | 4,750 |

**Expect** a grand total of USD 7,950.

## 2. Create the sales agreement

1. On the quote, open the arrow menu beside the buttons and choose **Create Sales Agreement**.
2. Set **Schedule Count** to 3, keep Monthly, and choose **Next**.

**Expect** a draft agreement, open on its Agreement Terms tab: three products over three months, 7,950 in all. Each quantity
is spread over the months: 2 buckets are 1, 1, 0.

3. Choose **Activate**. It asks nothing. **Expect** the status Activated; refresh the page if the button is still there.

## 3. Order the first month

1. On the agreement, choose **Create Order**, then **Next**.
2. Tick the products and choose **Next**.

**Expect** a draft order that starts tomorrow, with quantities 1, 1 and 2: USD 3,200.

## 4. Variant: keep the prices as a contract

1. Make a second quote. In **Browse Catalogs**, change the catalog to **Service Contracts** and add **Extended Warranty**,
   quantity 2, at 1,000 a year.
2. Choose **Create Sales Agreement**, set **Schedule Count** to 3, tick **Create Pricing Contract**, then choose **Next**.
3. On the screen about contract prices, keep Net Unit Price, choose **Create**, and **Create** again.

**Expect** an agreement of 2,000 and a draft contract that names the agreement and holds one price: Extended Warranty at
1,000 for one year.

> **Do not close the dialog on the contract prices screen.** Doing so left a draft agreement with no products behind
> [Measured: 2026-12-26, 264, ent-mfg harness build, once]. Delete it if that happens.

### Order more than one year

1. Activate this agreement, then choose **Create Order** and **Next**. With one product, the list shows a radio button.
2. Select the product and set **Number of Terms** to 3. A value of 0, 1.5 or 1,201 is refused: "Enter a whole number from 1
   to 1,200."

**Expect** a draft order of 3,000 that runs for three years.

### Quote from the contract

1. Open the contract. In the arrow menu choose **New Quote**, name it, then choose **Next** twice.

**Expect** a quote with one line, Extended Warranty at the contract's 1,000, for one year.

## Good to know

- **A quote may hold the same product twice,** for example at two prices. Each line becomes its own product on the
  agreement. Actual quantities are then wrong: each of the two rows showed the full ordered quantity
  [Measured: 2026-12-25, 264, ent-mfg scratch].
- **Actual quantities do not appear when an order is activated.** A daily run fills them in, or **Recalculate Actuals** on the
  agreement [Help]. Neither is part of this runbook.
- **A ramped quote loses its ramp.** Set the planned quantities by month on the agreement instead
  [Measured: 2026-12-25, 264, ent-mfg scratch].
- **A quote line with no price is refused,** and the message names the line [Measured: 2026-12-25, 264, ent-mfg scratch].
- **Deleting a line on a quote** takes effect only when you choose **Save** below the lines.
