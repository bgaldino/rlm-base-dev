# Manufacturing Rebates Metadata

Rebate Management metadata for the manufacturing build. With the `mfg_rebates` flag on (off by default; it needs `mfg_core` and `analytics`),
`prepare_manufacturing` deploys it twice, first with the job inactive (`deploy_post_manufacturing_rebates_inactive`), then as it is
(`deploy_post_manufacturing_rebates`), and loads the sample program (`insert_mfg_rebates_data`). The first deploy is for a second run: the org
refuses a deploy over an active job.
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

**The four mappings do not feed the job.** Their usage type is `EligibleProgramRebateType`, which Salesforce documents for the rebates card on a record page: the card's Eligible and Applied tabs find rebate types through these mappings ([Map Transaction Journals with Contracts and Orders](https://trailhead.salesforce.com/content/learn/modules/unified-sales-and-rebate-management-processes/map-transaction-journals-with-contracts-and-orders)). The same page maps the record's `AccountId` to `MemberId`, as the three source mappings here do with their account field (`QuoteAccountId` on a quote), and maps neither `ActivityDate` nor `UsageType`. It mentions no stored journals; that the mappings create none is inferred.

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

## Load order

Deploy this bundle before loading `datasets/sfdmu/mfg/en-US/mfg-rebates`. That plan reads the definition by its developer name and links its rebate type to it.

## An org that has the old names

The job and the four mappings had no `RLM_MFG_` prefix at first (`Aggregate_by_Member_Rebates`, `ObjectHierarchyRelationshipOpp` and so on). On an org
that has them, run these three in order. Nothing has to be deactivated first.

```bash
cci task run deploy_post_manufacturing_rebates_inactive --org <cci_alias>
```

```bash
cci task run deploy_post_manufacturing_rebates --org <cci_alias>
```

```bash
cci task run insert_mfg_rebates_data --org <cci_alias>
```

The new job and mappings are added beside the old ones, and the load moves the rebate type `Vol Qty` to the new job. **From then on, run only the
new job:** the old one still completes, but no longer totals anything. A rebate type of your own stays on the old job until you change its calculation job.
The old job and mappings stay in the org. The rebates card may find both sets of mappings; that was not checked. Removing the old ones was not tried.

## Writeback user

The definition leaves out `writebackUser`, the Id of the user whose permissions decide which fields the job may write. A user Id is valid only in the org it came from, and the deployment reference says to delete the value before deploying. Deployed without one, the org filled in the deploying user. A retrieve therefore brings an Id back: do not commit it.

If the run fails with `USER_ERROR_ACCESS_MISSING`, look at Data Pipelines first. On a manufacturing build without the QuantumBit brand the
job was refused with that error, also after the user got the Data Pipelines Base User permission set directly. That assignment was removed
again, `sonicEnabled` was turned on, and the job ran for the same user, who then had the set only through the groups the build assigns [Measured: 2026-12-25, 264, manufacturing scratch build].

## Checked on an org

On a Release 264 scratch org built with the manufacturing data and the Badger brand (2026-12-25):

- **Deploy:** the definition is Active and every value in the files is there. The org adds defaults, and it returns lookup fields by relationship name (`Member` for `MemberId`). It also filled in `parentRelationshipFieldName` as `SalesAgreement` on the sales agreement mapping, which leaves that value out.
- **First run on an org without the job** (a second scratch org): the three steps ran through `prepare_manufacturing`. The first deploy created the
  job Inactive, the second made it Active under the same Id. The same three steps then ran again with the job Active, and passed.
- **Beside the old names** (a third scratch org): the platform accepted the new job and a second mapping for the same objects. The rebate type kept its
  Id and moved to the new job, which updated the existing total. The old job, run once more, completed and changed nothing.
- **With account forecasting in the same run** (`mfg_aaf` and `mfg_rebates` on; a fourth scratch org, without the job): the forecasting steps and then
  these three passed, twice. The rebate member is on the one `Acme`, which the forecast load had created, and the forecast's 200 facts were unchanged.
- **Second run:** the plain deploy over the active job was refused ("You can't edit an active Data Processing Engine definition"). With the inactive deploy before it, both succeeded, twice in a row; the job kept its Id and ended Active.
- **Job:** with one journal, it wrote one aggregate for `Acme`, `Vol Qty` and `FQ4 FY 2026`, with 10 units and an amount of 1,000. After a second journal, the next run updated the same record to 20 and 2,000.
- The job totals transactions. It does not work out what is paid, and it created no `RebatePayment`.

Not checked yet:

- The rebates card has not been opened on an opportunity, a quote or a sales agreement: no page here shows it.
- `RLM_MFG_ObjectHierarchyRelationshipTJ`, which maps journals to aggregates, has the usage type `EligibleProgramRebateType`, although the Metadata API also has `MapJournalToMemberAggregate`. The job does not read this mapping, so its run says nothing about it. It stays as it was because no public page found describes the other value.
