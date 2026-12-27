# Manufacturing Rebates Metadata

Rebate Management metadata for the manufacturing build. With the `mfg_rebates` flag on (off by default; it needs `mfg_core` and `analytics`),
`prepare_manufacturing` deploys it (`deploy_post_manufacturing_rebates`, step 18) and loads the sample program (`insert_mfg_rebates_data`, step 19).
[Running it again](#running-it-again) leaves a job alone that equals the file.
**A new build shows a program with no calculated rebates** until you [add a journal and run the job](#calculate-rebates-for-the-sample-program).

## Contents

| Component | What it does |
|---|---|
| `batchCalcJobDefinitions/RLM_MFG_Aggregate_by_Member_Rebates` | Data Processing Engine definition. Sums the amount and quantity of eligible transaction journals by program member, rebate type and payout period, then upserts `RebateMemberProductAggregate` |
| `ObjectHierarchyRelationship/RLM_MFG_ObjectHierarchyRelationshipOpp` | Maps an opportunity and its products to `TransactionJournal` |
| `ObjectHierarchyRelationship/RLM_MFG_ObjectHierarchyRelationshipQuote` | Maps a quote and its lines to `TransactionJournal` |
| `ObjectHierarchyRelationship/RLM_MFG_ObjectHierarchyRelationshipSalesAgreement` | Maps a sales agreement and its products to `TransactionJournal` |
| `ObjectHierarchyRelationship/RLM_MFG_ObjectHierarchyRelationshipTJ` | Maps `TransactionJournal` to `RebateMemberProductAggregate` |

## What the org needs

- Rebate Management, with its objects visible to the deploying user, and sales agreements for the sales agreement mapping.
- Multiple currencies turned on: three of the four mappings name `CurrencyIsoCode`.
- Data Pipelines, because the definition's `executionPlatformType` is `CRMA`. That is `sonicEnabled` in the Analytics settings, on top of
  CRM Analytics itself. A build with `analytics` turns both on. On an older org without the QuantumBit brand, run
  `cci task run deploy_post_analytics_settings --org <cci_alias>` before the job.
- For the definition, the [deployment reference](../../docs/salesforce/264/dev-guide/articles/deployment-industries-common-components-metadata.md) lists, among others, the Data Pipeline User permission set, read access to every source object and field for both the deploying user and the Analytics Integration User, and create and update access to `RebateMemberProductAggregate`.

## The mappings and the job are separate

**The four mappings do not feed the job.** Their usage type is `EligibleProgramRebateType`, which Salesforce documents for the rebates card on a record page: the card's Eligible and Applied tabs find rebate types through these mappings ([Map Transaction Journals with Contracts and Orders](https://trailhead.salesforce.com/content/learn/modules/unified-sales-and-rebate-management-processes/map-transaction-journals-with-contracts-and-orders)). The same page maps the record's `AccountId` to `MemberId`, as the three source mappings here do with their account field (`QuoteAccountId` on a quote), and maps neither `ActivityDate` nor `UsageType`. It mentions no stored journals; that the mappings create none is inferred. [What the card showed](#the-rebates-card).

The job reads stored `TransactionJournal` records. It counts a journal only when all of these hold:

- `UsageType` is `Rebates`.
- `MemberId` is the Id of an active rebate program member, not of an account.
- `ActivityDate` is inside an active payout period of the member's program.
- That program is active and has an active rebate type linked to this definition through `CalcObjectId`.
- The journal passes that rebate type's product filter and filter criteria.

`datasets/sfdmu/mfg/en-US/mfg-rebates` has no journals, so on that data alone the job has nothing to total.

## Calculate rebates for the sample program

For a test or a demo; no build step does this. The job needs Data Pipelines ([above](#what-the-org-needs)). Each run of the first command adds one more journal.

1. Add a journal for the program's member: 10 units, 1,000 USD, dated now.

   ```bash
   cci task run create_test_rebate_journal --org <cci_alias>
   ```

2. Get the job's Id.

   ```bash
   sf data query -q "SELECT Id FROM BatchCalcJobDefinition WHERE DeveloperName = 'RLM_MFG_Aggregate_by_Member_Rebates'" --target-org <sf_alias_or_username>
   ```

3. Start the job with a REST call. From Apex, `Invocable.Action.createCustomAction` refused it: `"dataProcessingEngineAction" isn't a valid action type` [Measured: 2026-12-25, 264, ent-mfg scratch].

   ```bash
   sf api request rest "/services/data/v68.0/actions/custom/dataProcessingEngineAction/RLM_MFG_Aggregate_by_Member_Rebates" --method POST --body '{"inputs":[{"BatchCalcJobDefinitionId":"<job_id>"}]}' --target-org <sf_alias_or_username>
   ```

4. The reply `isSuccess: true` means only that the run was accepted. Wait for `Completed` (about five minutes on a scratch org), and read the reason if it failed.

   ```bash
   sf data query -q "SELECT Status, ErrorDescription, StartTime, EndTime FROM BatchJob WHERE BatchJobDefinitionName = 'RLM_MFG_Aggregate_by_Member_Rebates' ORDER BY CreatedDate DESC LIMIT 1" --target-org <sf_alias_or_username>
   ```

5. Read the result: one row per member, rebate type and payout period.

   ```bash
   sf data query -q "SELECT RebateProgramMember.Name, ProgramRebateType.Name, RebateProgramPayoutPeriod.Name, TotalQuantity, TotalTransactionAmount FROM RebateMemberProductAggregate" --target-org <sf_alias_or_username>
   ```

## A period that loses its last journal keeps its old total

**The job never resets a total to zero.** When the only eligible journal of a payout period is deleted, or its date is corrected into another period, the
next run leaves the old period's total as it was. A moved journal is then counted in both periods. A period that still has a journal is recalculated
correctly [Measured: 2026-12-26, 264, ent-mfg scratch: one journal moved, one deleted, both old totals kept].

The nodes are those of Salesforce's own template "Aggregate by Member": all 31 match, by name, the list on
[Trailhead](https://trailhead.salesforce.com/content/learn/modules/data-processing-engine-in-rebate-management/explore-the-cloned-dpe-definition).
The template's settings inside each node cannot be read through the API, so those were not compared. The logic is kept as it came.

After you delete or move a period's last journal, do one of these, then run the job. Both were run:

- **Add a journal of 0 units and an amount of 0** for the same member, dated in the emptied period. The job sets the total to 0 and 0 on the same record.
- **Delete the period's `RebateMemberProductAggregate` record.** The job does not create it again. Whether a payout that already uses the record stops this was not checked.

## Load order

Deploy this bundle before loading `datasets/sfdmu/mfg/en-US/mfg-rebates`. That plan reads the definition by its developer name and links its rebate type to it.

## Running it again

`deploy_post_manufacturing_rebates` deploys the four mappings on every run. What it does with the job depends on the org:

| The job on the org | What the task does |
|---|---|
| Not there | Creates it Active, in one deploy |
| Active and equal to the file | Leaves it as it is |
| Different from the file, or Inactive | Leaves it as it is, with a warning that names what differs and the command that replaces it |

**So a build never changes a job that is on the org.** A change to the job in this repository, or an Inactive job's activation, reaches such an org only
when you run this:

```bash
cci task run deploy_post_manufacturing_rebates --org <cci_alias> -o replace_when_different true
```

**That deactivates an Active job for a moment.** It logs what differs, deactivates the job with the org's own content, deploys the file as Active and
reads it back. Any edit made in the org is overwritten. To keep a changed job, copy it under another name and point your rebate type at the copy.

After a warning the build goes on, and the load works: the plan's rebate type finds the job by its developer name. The org's own job then totals the
rebates, so its logic may be older than this repository's, and while it is Inactive nothing is totalled.

The four mappings are deployed in every case but one: when the org's job cannot be read at the start, nothing is deployed. They feed the rebates card and the job does not read them, so they do not depend on its version.

**Equal** means that the org holds each element of the file with the same value, and as many of each repeated element. The task does not notice these
edits in the org, so on their own they give no warning, and a replacement drops them without naming them:

- **An element that the file does not have at that place,** added or changed. The writeback user is one.
- **The order** of repeated elements.
- **The same value written in another form:** spaces around it, `True` for `true`, `1.0` for `1`, an empty element for none, and a missing element
  where the file says `false`.

If the replacement of an Active job fails or is interrupted, the task deploys the org's own job again, Inactive and then Active, and reads the org once. The
message says what the org holds, or that it could not be read, and whether a deploy may still be running. If you interrupt that too, the last
message in the log says that the job may be Inactive: run the command above again. If one read fails after a good deploy, the task reads once more before it puts anything back.

Limits of this:

- **A job that a build created, and that the org stored Inactive or changed,** makes that build fail. The next build finds a job on the org, so it leaves
  it with the warning; the command above repairs it. This was not seen: every job created read back Active and equal to the file.
- **"Not there" rests on two readings:** a retrieve that returns no file and a query that finds no job. If both are wrong, the task sends the job as a
  new one. The platform refuses that when the job is Active, and accepts it when it is Inactive.
- **With `replace_when_different` true, a job that was never changed can end Inactive:** when its deactivation is refused, the task still puts the org's own
  job back, Inactive and then Active, and the org can accept the first and refuse the second. The message then says that the job is Inactive.
- **A deploy that finishes after the last read** makes the state in the message out of date. The message says when a deploy may still be running.

The platform is the reason for the steps. An Active job takes only a change of status: a deploy that sends anything as Active is refused ("You can't
edit an active Data Processing Engine definition"), also the same content, and a deploy that sends a changed body as Inactive succeeds, deactivates
the job and drops the change without a message [Measured: 2026-12-26, 264, ent-mfg scratch].

The load reads back too. It stops before it writes anything when the org lacks the job, or has two accounts named `Acme` or two programs named
`Global Incentive Program`. After it, it compares what the plan sends with the org, except
three lookup columns that are blank in the files, and it warns if you fill one: `RebateProgramMember.ShipToAccount.Name`, `ProgramRebateType.UnitOfMeasure.Name` and
`ProgramRebateTypeBenefit.Product.Name`.

## Read it back

Both tasks read back what they wrote and fail when it differs, except the four mappings. Nothing here is asynchronous, so there is nothing to wait for.

- **The job:** the one line `"status": "Active",`. The status is in the definition's metadata, not a column.

  ```bash
  sf data query --use-tooling-api -q "SELECT Metadata FROM BatchCalcJobDefinition WHERE DeveloperName = 'RLM_MFG_Aggregate_by_Member_Rebates'" --target-org <sf_alias_or_username> --json | grep '"status": "'
  ```

- **The mappings:** the retrieved files hold every value of the four files in `ObjectHierarchyRelationship/`, with lookup fields by
  relationship name (`Member` for `MemberId`).

  ```bash
  sf project retrieve start --metadata "ObjectHierarchyRelationship:RLM_MFG_*" --target-org <sf_alias_or_username> --target-metadata-dir <scratch_dir> --unzip
  ```

- **The load:** one row, whose `CalcObject.DeveloperName` is the job's name. With another name there, this job does not total the rebate type.

  ```bash
  sf data query -q "SELECT Name, Status, RebateProgram.Name, CalcObject.DeveloperName FROM ProgramRebateType WHERE RebateProgram.Name = 'Global Incentive Program'" --target-org <sf_alias_or_username>
  ```

## An org that has the old names

Before this bundle reached `main`, the job and the four mappings had no `RLM_MFG_` prefix (`Aggregate_by_Member_Rebates`,
`ObjectHierarchyRelationshipOpp` and so on). Two kinds of org have the old names: one built from an unmerged branch has all five. One where an
earlier `mfg-rebates` plan was loaded has a job of the old name, made by hand because that plan named it, and a rebate type that uses it.
On both, run these two in order.

```bash
cci task run deploy_post_manufacturing_rebates --org <cci_alias>
```

```bash
cci task run insert_mfg_rebates_data --org <cci_alias>
```

The new job and mappings are added beside the old ones, and the load moves the rebate type `Vol Qty` to the new job. **From then on, run only the
new job:** the old one still completes, but no longer totals anything. A rebate type of your own stays on the old job until you change its calculation job.
The old and new mappings have the same labels: in Setup, tell them apart by developer name, which starts with `RLM_MFG_` on the new ones.
With both sets on the org, [the rebates card](#the-rebates-card) listed the rebate once. Removing the old job and mappings was not run.

## The rebates card

With `ux` on, the card is on the Incentives tab of a quote and in the sidebar of a sales agreement. For a member of the program it lists each
rebate type that applies, with a quantity, the tiers crossed and an amount. The quantity is the record's own plus the total the job has
stored for the member in the current payout period. Both were read as administrator on an org whose stored total was 20 units [Measured: 2026-12-26, 264, ent-mfg scratch]:

| Record of `Acme` | Its own quantity | On the card, `Vol Qty` |
|---|---|---|
| A quote for 25 units | 25, the lines' `Quantity` | 45 units, 3 tiers crossed, $450.00 |
| A new sales agreement for 25 units | 0, its products' `TotalActualQuantity` | 20 units, 3 tiers crossed, $200.00 |

So an agreement counts its actual quantity, not the planned one. That org also had the mappings under their
[old names](#an-org-that-has-the-old-names); the card listed the rebate once.

## Writeback user

The definition leaves out `writebackUser`, the Id of the user whose permissions decide which fields the job may write. A user Id is valid only in the org it came from, and the deployment reference says to delete the value before deploying. Deployed without one, the org filled in the deploying user [Measured: 2026-12-26, 264, ent-mfg scratch]. When the task puts the org's own job back, it sends the user that job had. Whether the org keeps that user or fills in the one who runs the task was not measured: in every run they were the same. The task does not compare the writeback user, so check it if another user deployed the job. A retrieve therefore brings an Id back: do not commit it.

If the run fails with `USER_ERROR_ACCESS_MISSING`, look at Data Pipelines first. On a manufacturing build without the QuantumBit brand the
job was refused with that error, also after the user got the Data Pipelines Base User permission set directly. That assignment was removed
again, `sonicEnabled` was turned on, and the job ran for the same user, who then had the set only through the groups the build assigns [Measured: 2026-12-25, 264, manufacturing scratch build].

## Checked on an org

On Release 264 scratch orgs built with the manufacturing data (2026-12-25, or as dated):

- **Deploy:** the definition is Active and every value in the files is there. The org adds defaults, and it returns lookup fields by relationship name (`Member` for `MemberId`). It also filled in `parentRelationshipFieldName` as `SalesAgreement` on the sales agreement mapping, which leaves that value out.
- **The job's deploy, each case** (2026-12-26): created Active in one deploy on an org without it; left alone, with the same last modified date, when
  equal; replaced after an edit in the org (Active, Inactive, Active, same Id, about 15 seconds); activated when it was Inactive. With a file that
  the org refuses, the task failed and the org's edited job was Active again.
- **The load's checks** (2026-12-26): refused without the job, and with a second account named `Acme`; nothing was loaded either time. One tier's value,
  changed on the org before the comparison, was reported.
- **Both steps through `prepare_manufacturing`, after account forecasting** (2026-12-26, `mfg_aaf` and `mfg_rebates` on, the job already on the org): passed twice,
  and the job stayed Active throughout. The rebate member is on the one `Acme`, which the forecast load had created, and the forecast's 200 facts were unchanged.
- **Beside the old names:** the platform accepted the new job and a second mapping for the same objects. The rebate type kept its
  Id and moved to the new job, which updated the existing total. The old job, run once more, completed and changed nothing.
- **Job:** with one journal, it wrote one aggregate for `Acme`, `Vol Qty` and `FQ4 FY 2026`, with 10 units and an amount of 1,000. After a second journal, the next run updated the same record to 20 and 2,000. The job reads the day of `ActivityDate` in GMT: a
  journal of 2027-01-01 03:00 GMT, still 2026 in the org's time zone, was counted in `FQ1 FY 2027`.
- The job totals transactions. It does not work out what is paid, and it created no `RebatePayment`.

Not checked yet:

- The rebates card on an opportunity: no opportunity page here shows it.
- The card's tab for eligible rebates, which both pages leave off.
- `RLM_MFG_ObjectHierarchyRelationshipTJ`, which maps journals to aggregates, has the usage type `EligibleProgramRebateType`, although the Metadata API also has `MapJournalToMemberAggregate`. The job does not read this mapping, so its run says nothing about it. It stays as it was because no public page found describes the other value.
