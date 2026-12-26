# Object-to-Plan Mapping

Which SObject lives in which data plan, its externalId, operation, and upstream dependencies.

> **No shipped plan uses `Insert` + `deleteOldData` any more.** It was the pre-5.6.4 workaround for the
> relationship-traversal Upsert bugs (Bugs 2/3/5), which are **fixed on the enforced
> 5.6.4+ floor** — Upsert now matches on traversal externalIds. When authoring a *new*
> plan on 5.6.4+, use `Upsert` for traversal externalIds; of those bugs only Bug 4 (a `$$` lookup reference that's self-referential or doesn't match the parent's `externalId`) is live.

## qb-pcm (Product Catalog Management — 28 objects)

| SObject | externalId | Operation | Notes |
|---------|-----------|-----------|-------|
| AttributePicklist | `Name` | Upsert | |
| AttributePicklistValue | `Code` | Upsert | |
| UnitOfMeasureClass | `Code` | Upsert | |
| UnitOfMeasure | `UnitCode` | Upsert | |
| AttributeDefinition | `Code` | Upsert | |
| AttributeCategory | `Code` | Upsert | |
| AttributeCategoryAttribute | `AttributeCategory.Code;AttributeDefinition.Code` | Upsert | Junction |
| ProductClassification | `Code` | Upsert | Self-ref hierarchy |
| ProductClassificationAttr | `Name` | Upsert | |
| Product2 | `StockKeepingUnit` | Upsert | Central hub |
| ProductAttributeDefinition | `AttributeDefinition.Code;Product2.StockKeepingUnit` | Upsert | |
| ProductSellingModel | `Name;SellingModelType` | Upsert | |
| ProrationPolicy | `Name` | Upsert | |
| ProductSellingModelOption | `Product2.StockKeepingUnit;ProductSellingModel.Name;ProductSellingModel.SellingModelType` | Upsert | |
| ProductRampSegment | `Product.StockKeepingUnit;ProductSellingModel.SellingModelType;SegmentType` | Upsert | |
| ProductRelationshipType | `Name` | Upsert | |
| ProductComponentGroup | `Code` | Upsert | Self-ref hierarchy |
| ProductRelatedComponent | 5-field composite | Upsert | Bundle components |
| ProductComponentGrpOverride | `Name` | Upsert | `excluded: true` — placeholder |
| ProductRelComponentOverride | `Name` | Upsert | `excluded: true` — placeholder |
| ProductCatalog | `Code` | Upsert | |
| ProductCategory | `Code` | Upsert | Self-ref hierarchy |
| ProductCategoryProduct | `ProductCategory.Code;Product.StockKeepingUnit` | Upsert | Junction |
| ProductQualification | `Name` | Upsert | |
| ProductDisqualification | `Name` | Upsert | |
| ProductCategoryDisqual | `Name` | Upsert | |
| ProductCategoryQualification | `Name` | Upsert | |
| ProdtAttrScope | `Name` | Upsert | |

## qb-pricing

| SObject | externalId | Operation | Notes |
|---------|-----------|-----------|-------|
| CurrencyType | `IsoCode` | Upsert | |
| ProrationPolicy | `Name` | Update | Set fields only |
| ProductSellingModel | `Name;SellingModelType` | Readonly | From qb-pcm |
| AttributeDefinition | `Code` | Readonly | From qb-pcm |
| Product2 | `StockKeepingUnit` | Readonly | From qb-pcm |
| CostBook | `Name` | Upsert | |
| Pricebook2 | `Name;IsStandard` | Upsert | |
| PriceAdjustmentTier | 9-field composite | Upsert | Matches on the traversal key; no delete step (todo 298) |
| PriceAdjustmentSchedule | `Name` | Upsert | One per type, USD |
| AttributeBasedAdjRule | `Name` | Upsert | |
| AttributeAdjustmentCondition | 3-field composite | Upsert | Matches on the traversal key; no delete step (todo 298) |
| AttributeBasedAdjustment | 5-field composite | Upsert | Matches on the traversal key; no delete step (todo 298) |
| BundleBasedAdjustment | 8-field composite | Upsert | Matches on the traversal key; no delete step (todo 298) |
| PricebookEntry | `Product2.StockKeepingUnit;ProductSellingModel.Name;CurrencyIsoCode` | Upsert | Matches on the traversal key; no delete step (todo 298) |
| PricebookEntryDerivedPrice | 7-field composite | Upsert | 0 rows today; no delete step (todo 298) |
| CostBookEntry | 3-field composite | Upsert | Matches on the traversal key; no delete step (todo 298) |

## qb-billing (4 passes)

| SObject | externalId | Operation | Pass | Notes |
|---------|-----------|-----------|------|-------|
| AccountingPeriod | `Name;FinancialYear` | Upsert | 1 | |
| LegalEntity | `Name` | Readonly | 1 | Loaded by qb-tax (runs first) |
| LegalEntyAccountingPeriod | `Name` | Upsert | 1 | |
| PaymentTerm | `Name` | Upsert | 1 | |
| PaymentTermItem | `PaymentTerm.Name;Type` | Upsert | 1 | |
| BillingPolicy | `Name` | Upsert | 1 | |
| BillingTreatment | `Name` | Upsert | 1 | 15 treatments: 7 regions (US, CA, EU, UK, AU, CH, JP) × Advance/Arrears + Milestone |
| BillingTreatmentItem | `Name;BillingTreatment.Name` | Upsert | 1 | 18 items |
| Product2 | `StockKeepingUnit` | Update | 1 | Sets BillingPolicyId |
| GeneralLedgerAccount | `AccountingCode` | Upsert | 1 | |
| GeneralLedgerAcctAsgntRule | `Name` | Upsert | 1 | |
| PaymentRetryRuleSet | `Name` | Upsert | 1 | |
| PaymentRetryRule | `PaymentGatewayErrorCategory;PaymentRetryRuleSet.Name;RetryIntervalType` | Upsert | 1 | |
| BillingTreatmentItem | — | Update | 2 | Activate |
| BillingPolicy | `Name` | Readonly | 3 | Every status, so an Active policy is found |
| BillingTreatment | `Name` | Update | 3 | Set BillingPolicyId on Draft records |
| BillingTreatment | `Name` | Readonly | 4 | Every status |
| BillingPolicy | `Name` | Update | 4 | Set DefaultBillingTreatmentId on Draft records |

`SequencePolicy` and `SeqPolicySelectionCondition` are not SFDMU objects: `create_sequence_policies` creates them through the Connect API from `SequencePolicies.json` (15 policies: 14 active, 7 regions × Invoice/CreditMemo, and one inactive example). Keep that task. From API 67.0 the dev guide documents creating, updating and deleting both objects through the sObject API, so a data tool could move them [Dev guide: sforce-api-objects-sequencepolicy] [Dev guide: sforce-api-objects-seqpolicyselectioncondition]. The dev guide's field table still shows `DateStampFormat` and `IncrementByNumber` without Create, but on 264 the describe marks only `Prefix` and `Suffix` as not createable [Repo: scripts/erd/schema_diff/264-schema.json]. [Open: insert one policy and one condition that way, then post an invoice it should number]

## qb-tax (2 passes)

| SObject | externalId | Operation | Pass | Notes |
|---------|-----------|-----------|------|-------|
| LegalEntity | `Name` | Upsert | 1 | Authoritative source (7 entities) |
| TaxEngineProvider | `DeveloperName` | Upsert | 1 | |
| TaxEngine | `TaxEngineName` | Upsert | 1 | |
| TaxTreatment | `Name` | Upsert | 1 | |
| TaxPolicy | `Name` | Upsert | 1 | |
| Product2 | `StockKeepingUnit` | Update | 1 | Sets TaxPolicyId |
| TaxTreatment | — | Update | 2 | Activate |
| TaxPolicy | — | Update | 2 | Activate + set defaults |

## qb-rating (2 passes)

| SObject | externalId | Operation | Pass | Notes |
|---------|-----------|-----------|------|-------|
| UnitOfMeasure | `UnitCode` | Upsert | 1 | |
| UnitOfMeasureClass | `Code` | Upsert + skipExistingRecords | 1 | Inserts missing rows as Draft |
| UsageResourceBillingPolicy | `Code` | Upsert | 1 | |
| UsageResource | `Code` | Upsert + skipExistingRecords | 1 | Self-ref via TokenResourceId |
| Product2 | `StockKeepingUnit` | Update | 1 | Sets UsageModelType |
| UsageGrantRenewalPolicy | `Code` | Upsert | 1 | |
| UsageGrantRolloverPolicy | `Code` | Upsert | 1 | |
| UsageOveragePolicy | `Name` | Upsert | 1 | |
| UsageCommitmentPolicy | `Name` | Upsert | 1 | |
| ProductUsageResource (PUR) | `Product.StockKeepingUnit;UsageResource.Code` | Upsert + skipExistingRecords | 1 | Inserts missing PURs as Draft (todo 298) |
| UsagePrdGrantBindingPolicy | `Name;Product2.StockKeepingUnit` | Upsert | 1 | |
| RatingFrequencyPolicy | `RatingPeriod` | Upsert | 1 | |
| UnitOfMeasure, Product2 | — | Readonly | 2 | Lookup targets for the pass-2 updates |
| UnitOfMeasureClass | `Code` | Update | 2 | Corrections, without Status |
| UsageResource | `Code` | Update | 2 | Corrections, without Status |
| ProductUsageResource (PUR) | `Product.StockKeepingUnit;UsageResource.Code` | Update | 2 | Corrections, without Status or TokenResource |

Nothing in qb-rating is deleted or activated by SFDMU; `activateRatingRecords.apex` activates.

## qb-rating-entitlements (2 passes; runs after qb-rating)

| SObject | externalId | Operation | Pass | Notes |
|---------|-----------|-----------|------|-------|
| Policies, UoM, UoMClass, Product2 | — | Readonly | 1, 2 | Owned by qb-rating |
| ProductUsageResource (PUR) | `Id` | Readonly | 1, 2 | CSV generated per load from the target org (`parent_id_lookups.json`) |
| ProductUsageResourcePolicy (PURP) | `ProductUsageResourceId` | Upsert + skipExistingRecords, then Update | 1, 2 | Id resolved per org from the portable SKU + Code columns (upstream #1218 blocks the traversal key) |
| ProductUsageGrant (PUG) | `ProductUsageResourceId` | Upsert + skipExistingRecords, then Update without Status | 1, 2 | Same; one grant per PUR in this dataset |

## qb-rates (2 passes)

| SObject | externalId | Operation | Pass | Notes |
|---------|-----------|-----------|------|-------|
| Product2 | `StockKeepingUnit` | Update, then Readonly | 1, 2 | Sets UsageModelType |
| RateCard | `Name;Type` | Upsert, then Readonly | 1, 2 | |
| PriceBookRateCard | `PriceBook.Name;RateCard.Name;RateCardType` | Upsert | 1 | Auto-number Name; matches on the traversal key |
| RateCardEntry | 4-field composite | Upsert + skipExistingRecords, then Update without Status | 1, 2 | Missing entries insert as Draft; an Active or Inactive entry accepts only Status edits [Measured: 2026-12-14, 264.15.3, ent-r1 harness build] |
| RateAdjustmentByTier | 6-field composite | Upsert | 1 | `$$` value omits a blank UpperBound; can't be edited under an Active entry |

## qb-dro (17 objects)

| SObject | externalId | Operation | Notes |
|---------|-----------|-----------|-------|
| Product2 | `StockKeepingUnit` | Update | Sets DRO fields |
| ProductFulfillmentDecompRule | `Name` | Upsert | |
| ValTfrmGrp | `Name` | Upsert | Value transformation groups |
| ValTfrm | `Name` | Upsert | Value transformations |
| ProductDecompEnrichmentRule | `Name` | Upsert | `excluded: true` — placeholder |
| FulfillmentStepDefinitionGroup | `Name` | Upsert | |
| User | `Name` | ReadOnly | Assignee resolution |
| Group | `Name` | ReadOnly | Queue resolution |
| IntegrationProviderDef | `DeveloperName` | ReadOnly | |
| FulfillmentStepDefinition | `Name` | Upsert | Polymorphic AssignedToId |
| FulfillmentStepDependencyDef | `Name` | Upsert | |
| ProductFulfillmentScenario | `Name` | Upsert | |
| FulfillmentWorkspace | `Name` | Upsert | |
| FulfillmentWorkspaceItem | `FulfillmentWorkspace.Name;FulfillmentStepDefinitionGroup.Name` | Upsert | Auto-number Name; matches on the 5.6.4+ floor (todo 326) |
| FulfillmentFalloutRule | `Name` | Upsert | |
| FulfillmentStepJeopardyRule | `Name` | Upsert | |
| FulfillmentTaskAssignmentRule | `Name` | Upsert | |

## qb-price-revision

| SObject | externalId | Operation |
|---------|-----------|-----------|
| IndexRate | `Name` | Upsert |
| PriceRevisionPolicy | `Name` | Upsert |

## qb-clm

| SObject | externalId | Operation |
|---------|-----------|-----------|
| ClauseCatgConfiguration | `DeveloperName` | Upsert |
| ObjectStateDefinition | `Name` | Upsert |
| ObjectStateActionDefinition | `Name` | Upsert |
| ObjectStateValue | `Name;ObjectStateDefinition.Name` | Upsert (`skipExistingRecords`) |
| ObjectStateTransition | `Name;ObjectStateDefinition.Name` | Upsert (`skipExistingRecords`) |
| ObjectStateTransitionAction | `Name;ObjectStateDefinition.Name` | Upsert (`skipExistingRecords`) |

`DocumentClauseSet` is not in the plan: its `Category` is a picklist of the org's `ClauseCatgConfiguration` Ids, so the `insert_clm_clause_sets` task loads `DocumentClauseSet.csv` (README).

## qb-guidedselling-products

Product2 guided-selling field values are loaded as a separate decorator plan after `qb-pcm` creates the products and `deploy_post_guidedselling` deploys the RLM-prefixed fields.

| SObject | externalId | Operation | Notes |
|---------|------------|-----------|-------|
| Product2 | `StockKeepingUnit` | Update | Updates `RLM_Primary_Goal__c`, `RLM_Timeline__c`, and `RLM_Platform_Control__c` only; does not create products |

`mfg-guidedselling-products` is the manufacturing counterpart: the same object, key and operation, on eight `RLM_MFG_` fields, after `mfg-pcm` and `deploy_post_manufacturing_guidedselling`.

## Standalone Plans

| Plan | SObject | externalId | Operation |
|------|---------|-----------|-----------|
| qb-transactionprocessingtypes | TransactionProcessingType | `DeveloperName` | Upsert |
| qb-approvals | ApprovalAlertContentDef | `Name` | Upsert |
| qb-approvals | EmailTemplate | — | ReadOnly |
| scratch_data | Account | `Name` | Upsert |
| scratch_data | Contact | `Name` | Upsert |
| scratch_data | BillingAccount | `Name` | Upsert |
