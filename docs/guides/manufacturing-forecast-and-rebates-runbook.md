# Manufacturing Runbook: Forecast and Rebates

An account manager reads one customer's forecast by product and quarter. A rebate program adds up what a member has bought.

**Before you start:** [the org, the user and the app](manufacturing-demo-runbooks.md). Both use the sample account **Acme**.

## Account forecast

1. In the Revenue Cloud app open the **Advanced Forecasts** tab, then **Acme Forecast**.
2. Read the grid: category, product, measure, a total, then the quarters. It opens on the current quarter and the next six.
3. Tick **Show All Periods**. **Expect** 20 quarters. The products take two pages; the arrows are above the grid.

**What to say.** Each product has the account manager's figure, the opportunities' figure and the sales agreements' figure.
The org calculates the forecast as their average.

**What to point at.** Sulfuric Acid, the account manager's revenue: 124,984 in the total column.

- **The total covers all 20 quarters,** also when the page shows seven, so it does not add up to the columns in view.
- **The quarters depend on the day the org was built.** Orders are filled up to the quarter of the build. Do not name a
  quarter in a script; say "this quarter". To fix the quarters for a script, see
  [the plan's README](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md).
- **Quantities are far larger than revenues.** They are sample figures; do not present them as realistic.

## Rebates

**Do this ahead of a demo.** A calculation took four and a half minutes, adding a transaction needs a command, and no page
used here shows the total.

1. Add a transaction for the program's member, Acme: 10 units, USD 1,000, dated today.
2. Run the job **RLM_MFG_Aggregate_by_Member_Rebates** and wait until it is Completed.
3. Read the total.

The commands for the three steps are in
[Calculate rebates for the sample program](../../unpackaged/post_manufacturing_rebates/README.md#calculate-rebates-for-the-sample-program).

**Expect** one record for Acme, rebate type Vol Qty and the current quarter: 10 units and 1,000. After a second transaction
and a second run, **the same record** shows 20 and 2,000.

**Do not promise a payment.** The job totals purchases. It works out neither the tier reached nor an amount to pay.
