# Manufacturing Runbook: Forecast and Rebates

An account manager reads one customer's forecast by product and quarter. A rebate program adds up what a member has bought.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md). Both use the sample account **Acme**.

## Account forecast

1. <a id="step-forecast-1"></a>In the Revenue Cloud app open the **Advanced Forecasts** tab, then **Acme Forecast**. If the bar has no
   room for the tab, it is under **More**.
2. Read the grid: category, product, measure, a total, then the quarters. It opens on the current quarter and the next six.
3. <a id="step-forecast-3"></a>Tick **Show All Periods**. **Expect** 20 quarters. The products take two pages; the arrows are above the grid.

**What to say.** Each product has the account manager's figure, the opportunities' figure and the sales agreements' figure.
The org calculates the forecast as their average.

**What to point at.** Sulfuric Acid, the account manager's revenue: 3,690,800 in the total column.

- **The total covers all 20 quarters,** also when the page shows seven, so it does not add up to the columns in view.
- **The quarters depend on the day the org was built.** Orders are filled up to the quarter of the build. Do not name a
  quarter in a script; say "this quarter". To fix the quarters for a script, see
  [the plan's README](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md).
- **The figures are made up.** Each revenue is its quantity times the product's list price, but the quantities jump from one
  quarter to the next. Do not talk about a trend.

## Rebates

### Show the rebate on a quote

1. <a id="step-rebates-1"></a>Open the **Rebates** app from the App Launcher, then **Global Incentive Program**. This is the program, Active from 2025 to 2030.
2. Make a quote for **Acme**, as in the [sales agreement
   runbook](manufacturing-sales-agreement-runbook.md#1-quote-the-parts), and add 25 of any product,
   for example the Dirt Bucket.
3. <a id="step-rebates-3"></a>Open the quote's **Incentives** tab. **Expect** one rebate type, **Vol Qty**: 25 units, 3 tiers crossed, $250.00.
   Once a total is stored for Acme in the current quarter (below), its units are added: with 10 stored units, 35 and $350.00.

A sales agreement has the same card in its sidebar. It counts what was bought, not what is planned, so a new agreement shows
0 units and $0.00 until the program holds a total for Acme in the current quarter.

### Add up what a member has bought

**Do this ahead of a demo.** A calculation takes about five minutes, and adding a transaction needs a command.
Do it in the same calendar quarter as the demo: the card counts only the current quarter's total.

1. Add a transaction for the program's member, Acme: 10 units, USD 1,000, dated today.
2. Run the job **RLM_MFG_Aggregate_by_Member_Rebates** and wait until it is Completed.
3. <a id="step-add-up-3"></a>Read the total with the query, or on the card: it adds this total to the record's own quantity.

The commands for the three steps are in
[Calculate rebates for the sample program](../../unpackaged/post_manufacturing_rebates/README.md#calculate-rebates-for-the-sample-program).

**Expect** one record for Acme, rebate type Vol Qty and the current quarter: 10 units and 1,000. After a second transaction
and a second run, **the same record** shows 20 and 2,000.

**Do not promise a payment.** The job totals purchases. The card shows the tiers crossed and an amount, but no payment is made.
