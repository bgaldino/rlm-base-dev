# Manufacturing Rebates Metadata

Rebate Management metadata for the manufacturing build. **Nothing deploys this bundle yet:** no flag, flow step or package directory names it.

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
- CRM Analytics: the definition's `executionPlatformType` is `CRMA`.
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

## Load order

Deploy this bundle before loading `datasets/sfdmu/mfg/en-US/mfg-rebates`. That plan reads the definition by its developer name and links its rebate type to it.

## Writeback user

The definition leaves out `writebackUser`, the Id of the user whose permissions decide which fields the job may write. A user Id is valid only in the org it came from, and the deployment reference says to delete the value before deploying. Deployed without one, the org filled in the deploying user. A retrieve therefore brings an Id back: do not commit it.

## Deployed once, not run

Deployed to a Release 264 scratch org with the manufacturing features, and read back: the definition is Active and every value in the files is there. The org adds defaults, and it returns lookup fields by relationship name (`Member` for `MemberId`). It also filled in `parentRelationshipFieldName` as `SalesAgreement` on the sales agreement mapping, which leaves that value out.

Not checked yet:

- The job has not run, so no aggregate has been written.
- The rebates card has not been opened on an opportunity, a quote or a sales agreement.
- `TransactionJournal.TransactionAmount` as the target for the amount. The mappings originally wrote it to a field named `Distance`; they were changed to match the field the definition sums.
- The usage type of `RLM_MFG_ObjectHierarchyRelationshipTJ`. It maps journals to aggregates but uses `EligibleProgramRebateType`, although the Metadata API also has `MapJournalToMemberAggregate`.
