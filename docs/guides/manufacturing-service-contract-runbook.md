# Manufacturing Runbook: Service Contract and Invoice

A customer owns a machine. You sell a service contract for it, create the contract, and invoice both.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md). Use the administrator: the build's sales
rep [cannot activate the orders or open the administrator's service contract](manufacturing-demo-runbooks.md#what-the-sales-rep-cannot-do).

## 1. Give the account a machine

A build leaves the account with no assets, so sell one first.

1. On **Infinitech**, make an opportunity and a quote, as in the
   [sales agreement runbook](manufacturing-sales-agreement-runbook.md#1-quote-the-parts).
2. <a id="step-1-2"></a>Add one **414LP KAA Skid Steer Loader**. **Expect** 44,400: the loader at 43,800 and a bucket at 600, with tires and a year
   of warranty at no charge.
3. <a id="step-1-3"></a>On the quote choose **Create Order**, **Create Single Order**, **Finish**.
4. <a id="step-1-4"></a>Open the order, choose **Activate**, and **Activate** again.

**Expect** four assets on the account and four billing schedules. The account's **Assets** tab counts four and shows one row,
the loader; the other three are inside it.

## 2. Quote the service contract

1. On the account choose **Create Service Contract Quote**.
2. <a id="step-2-2"></a>Tick the loader and choose **Next**. Select the price book and choose **Next**. Tick **Service Contract** and choose **Next**.

Once a service contract is sold, the first list has an asset for it too; still tick the loader.

**Expect** a new quote of 15,250 in five lines: the service contract at 15,000, one maintenance visit at 250, and the
warranty and two discounts at 0.

## 3. Create the service contract

There are two ways. Show one, or both on the same quote. The invoice preview in part 4 needs the order of the second way; if
you show only the first, still create and activate that order.

### From the quote

1. <a id="step-quote-1"></a>In the quote's arrow menu choose **Create Service Contract**, then **Next**. The page stays on the quote.
2. <a id="step-quote-2"></a>Open the quote's **Related** tab. The new contract is in the **Service Contracts** list; refresh the page if it is not.

**Expect** a service contract of 15,000 with one line, which names the loader, and four entitlements. It is 15,000 and not
15,250 because only the service contract's own line is copied; the visit and the other parts become entitlements.

- **To show the loader,** open the contract, then its line.
- **To show the entitlements,** open the contract's **Related** tab: the **Entitlements** list is below the contract's lines.
  An org built before the page had this list shows them under **Entitlements** in the App Launcher.
- **The contract and its entitlements are Inactive** until their start date, ten days after you made the quote.

### From the order's fulfillment

1. On the quote choose **Create Order**, **Create Single Order**, **Finish**. Open the order and activate it.
2. <a id="step-order-2"></a>On the order's **Fulfillment** tab choose **View Orchestration Plan**. If the tab says that there is no
   orchestration plan, refresh the page: the plan is made just after the activation. **Expect** five steps, two of them done
   already. If the last card is cut off, choose **Zoom Out** above the plan. One of the two, **IoT Health Check**, stands for a
   call to an outside system. It is a mock that answers inside the org and sends nothing
   ([on an org built earlier](whats-new.md#mock-integrations-on-an-older-org), deploy it again first).
3. <a id="step-order-3"></a>Click the card **Work Order Completed** to select it, then choose **Complete** in its arrow menu. The menu is greyed out
   until the card is selected.
4. <a id="step-order-4"></a>The card **Create Service Contract** is now In Progress. Select it, choose **Launch Flow** in its arrow menu, then **Next**.

**Expect** the same result as from the quote: 15,000, one line, four entitlements. The new contract opens, and the step is
Completed. How to show the loader and the entitlements is at the end of [From the quote](#from-the-quote).

## 4. Invoice

1. <a id="step-4-1"></a>On the service contract's order, open the arrow menu and choose **Preview Invoices**. Set the date to the day the contract
   starts, ten days after you made its quote, and choose **Preview**. **Expect** 275: the visit at 250 plus 25 tax.
2. <a id="step-4-2"></a>Preview again with a date one year after that start. **Expect** 16,775: 15,250 plus 1,525 tax.

   The service contract is billed in arrears and the visit in advance, so the 15,000 is due only at the end of the year.
   Previewing posts nothing.
3. <a id="step-4-3"></a>On the loader's order, open the arrow menu and choose **Generate Invoices**. Keep today in **Target Date** and
   **Invoice Date**, set **Status** to **Posted**, and choose **Generate**.

**Expect** a posted invoice of 48,840: 44,400 plus 4,440 tax. Open it from the order's **All Invoices** tab, after a
reload of the page, or from the account's **Billing** tab: there it is in the **Invoices** list, below Settlements & Adjustments.

## Good to know

- **The order's All Invoices tab has a second list, Invoices, which stays empty.** It holds only invoices that name the order
  as their reference entity, and those made from billing schedules do not.
- **Settlements & Adjustments can show dates one day early.** On the account's **Billing** tab, a user whose time zone is west
  of UTC, as in America, sees the invoice date and the due date a day before the real ones; the invoice and the
  **Invoices** list are right. The table is the platform's own [Measured: 2026-12-27, 264, scratch: a day early in Los Angeles,
  right in London and Tokyo].
- **Create Service Contract needs a service contract on the quote.** Without one it says so and saves nothing.
- **Billing Schedule Groups on the order's Schedules tab does not list a group that has ended,** such as the machine's own from the
  day after its start date, or already on that date in a browser west of UTC, as in America. Click **Total** to see those too.
