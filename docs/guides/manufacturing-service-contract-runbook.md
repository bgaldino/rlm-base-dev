# Manufacturing Runbook: Service Contract and Invoice

A customer owns a machine. You sell a service contract for it, create the contract, and invoice both.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md).

## 1. Give the account a machine

A build leaves the account with no assets, so sell one first.

1. On **Infinitech**, make an opportunity and a quote, as in the
   [sales agreement runbook](manufacturing-sales-agreement-runbook.md#1-quote-the-parts).
2. Add one **414LP KAA Skid Steer Loader**. **Expect** 44,400: the loader at 43,800 and a bucket at 600, with tires and a year
   of warranty at no charge.
3. On the quote choose **Create Order**, **Create Single Order**, **Finish**.
4. Open the order, choose **Activate**, and **Activate** again.

**Expect** four assets on the account and four billing schedules.

## 2. Quote the service contract

1. On the account choose **Create Service Contract Quote**.
2. Tick the loader and choose **Next**. Tick the price book and choose **Next**. Tick **Service Contract** and choose **Next**.

**Expect** a new quote of 15,250 in five lines: the service contract at 15,000, one maintenance visit at 250, and the
warranty and two discounts at 0.

## 3. Create the service contract

There are two ways. Show one, or both on the same quote. The invoice preview in part 4 needs the order of the second way; if
you show only the first, still create and activate that order.

### From the quote

1. In the quote's arrow menu choose **Create Service Contract**, then **Next**. The page stays on the quote.
2. Open the quote's **Related** tab. The new contract is in the **Service Contracts** list; refresh the page if it is not.

**Expect** a service contract of 15,000 with one line, which names the loader, and four entitlements. It is 15,000 and not
15,250 because only the service contract's own line is copied; the visit and the other parts become entitlements.

### From the order's fulfillment

1. On the quote choose **Create Order**, **Create Single Order**, **Finish**. Open the order and activate it.
2. On the order's **Fulfillment** tab choose **View Orchestration Plan**. **Expect** five steps, two of them done already.
3. Click the card **Work Order Completed** to select it, then choose **Complete** in its arrow menu. The menu is greyed out
   until the card is selected.
4. The card **Create Service Contract** is now In Progress. Select it, choose **Launch Flow** in its arrow menu, then **Next**.

**Expect** the same result as from the quote: 15,000, one line, four entitlements. The new contract opens, and the step is
Completed.

## 4. Invoice

1. On the service contract's order, open the arrow menu and choose **Preview Invoices**. Set the date to the day the contract
   starts, ten days after you made its quote, and choose **Preview**. **Expect** 275: the visit at 250 plus 25 tax.
2. Preview again with a date one year after that start. **Expect** 16,775: 15,250 plus 1,525 tax.

   The service contract is billed in arrears and the visit in advance, so the 15,000 is due only at the end of the year.
   Previewing posts nothing.
3. On the loader's order, open the arrow menu and choose **Generate Invoices**. Set the date to today and the status to
   **Posted**, and choose **Generate**.

**Expect** a posted invoice of 48,840: 44,400 plus 4,440 tax.

## Good to know

- **Create Service Contract needs a service contract on the quote.** Without one it says so and saves nothing.
- **Billing Schedule Groups on the order's Schedules tab lists those of the whole account,** not only the order's.
