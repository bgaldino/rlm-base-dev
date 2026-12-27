# ERD Validation Report

Generated: 2026-11-29 18:34:16

> **What this reflects.** The `validate_erd_against_org.py` run on a fresh 264 default build
> (System Administrator, 2026-11-29), made **before** `--patch`. It is the evidence behind the
> reconcile, not the state after it. Applied afterwards: the 10 missing fields were added; the 516
> disagreements were corrected, except that 219 of the 447 `relationshipType` ones were not applied
> (the build reports `cascadeDelete: false` on every field, master-detail-like ones included, so a
> required reference keeps its ERD value and only a nillable one becomes Lookup); the 8 objects under
> *Not Found* were given `gatedBy`, so a rerun lists all nine under *Absent as Expected*; a test
> custom object that the build's polymorphic `RelatedRecordId` list named was left out of `refersTo`;
> and 11 of the 61 "not found in org" fields (empty relationship-name stubs such as
> `Dispute.Invoice`) were removed. The other 50 are feature-gated, cross-cloud or tax-gated fields
> kept on purpose. To refresh this file, rerun the validator
> against a fresh build with `--report` set to a path under `/tmp`, copy the result here, and write
> this block again: a direct write erases it.

## Summary

| Metric | Count |
|--------|-------|
| Objects validated | 265 |
| Objects not found in org | 8 |
| Objects absent as expected (gated by an org setting) | 1 |
| Objects that could not be described (errored) | 0 |
| Existing ERD fields whose metadata disagrees with the org | 516 |
| Objects with field gaps | 3 |
| Fields in org missing from ERD | 10 |
| Relationships in org missing from ERD | 0 |
| ERD fields not found in org | 61 |

## Objects Not Found in Org

The org answered that these `erd-data.json` objects do not exist (NOT_FOUND /
INVALID_TYPE). They may need a license, a permission or a feature, or the running
user may lack read access to them.

- `AssetDowntimePeriod` (Transaction Management)
- `AssetOwnerSharingRule` (Transaction Management)
- `AssetShare` (Transaction Management)
- `AssetWarranty` (Transaction Management)
- `PricingProcedureResolution` (Salesforce Pricing)
- `ProductPriceHistoryLog` (Salesforce Pricing)
- `ProductPriceRange` (Salesforce Pricing)
- `ProductSellingModelDataTranslation` (Salesforce Pricing)

## Objects Absent as Expected

Not found, and the ERD entry records the org setting that gates them (`gatedBy`).

- `AssetTag` (Transaction Management): gated by Tags: personal or public tags enabled in Setup (Tag Settings)

## Per-Object Gaps

### BillingAccount
Domain: Billing (Core Object) | ERD fields: 32 | Org fields: 39

**Data fields in org, missing from ERD (8):**

- *double*: `ShippingLatitude`, `ShippingLongitude`
- *picklist*: `ShippingGeocodeAccuracy`
- *string*: `ShippingCity`, `ShippingCountry`, `ShippingPostalCode`, `ShippingState`
- *textarea*: `ShippingStreet`

**ERD fields not found in org (1):**

- `SavedPaymentMethod`

**ERD fields whose metadata disagrees with the org (8):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |
| `BillDayOfMonth` | type | reference | int |
| `BillToContactId` | relationshipType | (none) | Lookup |
| `EmailTemplateId` | relationshipType | (none) | Lookup |
| `InvoiceDocumentTemplateId` | relationshipType | (none) | Lookup |
| `PaymentTermId` | relationshipType | (none) | Lookup |
| `SavedPaymentMethodId` | relationshipType | (none) | Lookup |
| `ShippingAddress` | type | (none) | address |

### Dispute
Domain: Billing (Core Object) | ERD fields: 16 | Org fields: 16

**Data fields in org, missing from ERD (1):**

- *picklist*: `Status`

**ERD fields not found in org (1):**

- `Invoice`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `InvoiceId` | relationshipType | (none) | Lookup |

### Order
Domain: Transaction Management (Core Object) | ERD fields: 83 | Org fields: 81

**Data fields in org, missing from ERD (1):**

- *string*: `OrderManagementReferenceIdentifier`

**ERD fields not found in org (3):**

- `FulfillmentPlan`
- `SalesTransactionType`
- `TotalAdjustmentAmount`

### Account
Domain: Transaction Management (Core Object) | ERD fields: 46 | Org fields: 44

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |

### AccountBillingAccount
Domain: Billing (Core Object) | ERD fields: 7 | Org fields: 6

**ERD fields not found in org (1):**

- `Account`

### AccountingPeriod
Domain: Billing | ERD fields: 13 | Org fields: 12

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### ApprovalSubmission
Domain: Advanced Approvals | ERD fields: 15 | Org fields: 13

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `FlowOrchestrationInstanceId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `RelatedRecordId` | refersTo | Account, AccountBillingAccount, AccountingPeriod, AdAvailabilityViewConfig, Address, AgentWork, AiJobRun, AiJobRunItem, AnalyticsUserAttrFuncTkn, ApprovalSubmission, ApprovalSubmissionDetail, ApprovalWorkItem, ApprovalWorkItemCondition, ApprovalWorkItemCriteria, Assessment, AssessmentDefinition, AssessmentEnvelope, AssessmentEnvelopeItem, AssessmentQuestion, AssessmentQuestionAssignment, AssessmentQuestionResponse, AssessmentQuestionSet, AssessmentQuestionVersion, AssessmentSavedSession, AssessmentSignature, Asset, AssetAction, AssetActionSource, AssetActionSrcPriceAdjustment, AssetContractRelationship, AssetRateAdjustment, AssetRateCardEntry, AssetRelationship, AssetStatePeriod, AssociatedLocation, AsyncOperationTracker, AttrPicklistExcludedValue, AttributeAdjustmentCondition, AttributeBasedAdjRule, AttributeBasedAdjustment, AttributeCategory, AttributeCategoryAttribute, AttributeDefinition, AttributePicklist, AttributePicklistValue, AuditTrailFileExport, AuthFormRequestRecord, AuthorizationForm, AuthorizationFormConsent, AuthorizationFormDataUse, AuthorizationFormText, AutomationPipelineExec, AutomationPipelineExecPart, BatchJob, BatchJobPart, BatchJobPartFailedRecord, BillingAccount, BillingArrangement, BillingArrangementLine, BillingForecast, BillingMilestonePlan, BillingMilestonePlanItem, BillingPolicy, BillingSchedule, BillingScheduleGroup, BillingTreatment, BillingTreatmentItem, BindingObjUsageRsrcPlcy, BindingObjectCustomExt, BindingObjectRateAdjustment, BindingObjectRateCardEntry, BsgRelationship, BundleBasedAdjustment, BusinessBrand, BusinessMilestone, BusinessProfile, BuyerAccount, BuyerGroup, BuyerGroupMember, CalculatedInsightRangeBound, CalculationMatrixActionLog, Campaign, CartAction, CartDeliveryGroupMethodAdj, CartItem, CartItemDetail, CartItemPriceAdjustment, CartRelatedItem, CartTax, CartValidationOutput, Case, CaseComment, CaseParticipant, CaseProceeding, CaseProceedingParticipant, CaseProceedingResult, CaseServiceProcessExtension, ChannelProgram, ChannelProgramLevel, ChannelProgramMember, CollaborationGroup, CollectionPlan, CollectionPlanItem, CollectionPlanReason, CommSubscription, CommSubscriptionChannelType, CommSubscriptionConsent, CommSubscriptionTiming, CommerceConfigRelatedRecord, Contact, ContactPointAddress, ContactPointConsent, ContactPointEmail, ContactPointOttSvc, ContactPointPhone, ContactPointTypeConsent, ContactRequest, ContentDocument, ContentLink, ContentSource, ContentVersion, ContextDefinitionSync, Contract, ContractDocVerContentDoc, ContractDocVersionSection, ContractDocumentReview, ContractDocumentVersion, ContractItemPrice, ContractItemPriceAdjTier, ContractLineItem, ConvEntryRelatedRecordCopy, ConversationApiLog, ConversationApiLogObjSum, ConversationEntryCopy, CostBook, CostBookEntry, Coupon, CouponCodeRedemption, CreditMemo, CreditMemoInvApplication, CreditMemoLine, CreditMemoLineTax, Customer, DataUseLegalBasis, DataUsePurpose, DebitMemo, DebitMemoLine, DebitMemoLineTax, DelegatedAccount, DeliveryEstimationSetup, DevopsActivityLog, DevopsEnvironment, DevopsRequestInfo, DigitalSignature, Dispute, DisputeItem, DocChkItemValidatedTarget, DocClauseContentTokenTrkg, DocGenerationBatchProcess, DocGenerationQueryResult, DocTemplateSectionCondition, DocumentAuthoredContent, DocumentChecklistItem, DocumentClause, DocumentClauseContentToken, DocumentClauseSet, DocumentDecisionRequirement, DocumentEnvelope, DocumentGenerationProcess, DocumentRecipient, DocumentTemplate, DocumentTemplateContentDoc, DocumentTemplateSection, DocumentTemplateToken, DuplicateRecordItem, DuplicateRecordSet, EmailMessage, EmpUserProvisionProcessErr, EngagementAttendee, EngagementChannelType, EngagementInteraction, EngagementTopic, Entitlement, EntitlementContact, EntityMilestone, ExpressionFilter, ExpressionFilterCriteria, ExpressionSetConstraintObj, ExternalEventMapping, ExtlRecShrStagedRecord, FlowOrchestrationInstance, FlowOrchestrationVersion, FulfillmentFalloutRule, FulfillmentOrder, FulfillmentOrderItemAdjustment, FulfillmentOrderItemTax, FulfillmentOrderLineItem, FulfillmentStep, FulfillmentStepDefinition, FulfillmentStepDefinitionGroup, FulfillmentStepDependencyDef, FulfillmentStepJeopardyRule, FulfillmentTaskAssignmentRule, FulfillmentWorkspace, FulfillmentWorkspaceItem, GeneralLdgrAcctPrdSummary, GeneralLedgerAccount, GeneralLedgerAcctAsgntRule, GeneralLedgerJrnlEntryRule, GeneratedDocument, GeneratedDocumentSection, GeoCountry, GeoState, GoalAssignment, GoalDefinition, Idea, Image, IndexRate, Individual, InfoAuthRequestForm, InfoAuthorizationRequest, IntegrationProviderDcsnRqmt, IntegrationProviderExecution, InvBatchDraftToPostedRun, InventoryItemReservation, InventoryReservation, Invoice, InvoiceBatchRun, InvoiceBatchRunCriteria, InvoiceBatchRunRecovery, InvoiceDocument, InvoiceLine, InvoiceLineRelationship, InvoiceLineTax, Knowledge__ka, Knowledge__kav, Lead, LegalEntyAccountingPeriod, LinkedArticle, Location, LocationGroup, LocationGroupAssignment, LocationShippingCarrierMethod, LocationTrustMeasure, Macro, MacroInstruction, MacroUsage, ManagedContentVariant, MerchAccPaymentMethodSet, MerchAccPaymentMethodType, MerchantAccount, MessagingSessionClient, MultipartyInfoAuthRequest, ObjectStateActionDefinition, ObjectStateDefinition, ObjectStateTransition, ObjectStateTransitionAction, ObjectStateValue, Obligation, OmniComponentErrorLog, OmniGlobalAutoNumber, OmniProcessAsmtQuestionVer, OperatingHours, OperatingHoursHoliday, Opportunity, OpportunityRelatedDeleteLog, Order, OrderAction, OrderAdjustmentGroup, OrderChgReasonCategMap, OrderDeliveryGroup, OrderDeliveryMethod, OrderItem, OrderItemAdjustmentLineItem, OrderItemDetail, OrderItemGroup, OrderItemRateAdjustment, OrderItemRateCardEntry, OrderItemRecipient, OrderItemRelationship, OrderItemTaxLineItem, OrderItemUsageRsrcGrant, OrderItemUsageRsrcPlcy, OrderSummary, OrderSummaryAdditionalInfo, OrderSummaryRoutingSchedule, OrgMetricScanSummary, Organization, OutboundEngagementTemplate, OutboundEngmtContentRsrc, PartnerFundAllocation, PartnerFundClaim, PartnerFundRequest, PartnerMarketingBudget, PartyConsent, PaymentAdviceInvoiceRecile, PaymentAdviceReconciliation, PaymentCreditLinePayment, PaymentCreditTransaction, PaymentLink, PaymentSchedule, PaymentScheduleItem, PendingServiceRouting, PersonLifeEvent, PickTicket, PickTicketAssignment, PickTicketProduct, PriceBookEntryDerivedPrice, PriceBookRateCard, PriceRevisionPolicy, PricingAdjBatchJob, PricingAdjBatchJobLog, PricingApiExecution, PricingProcessExecution, ProcessException, ProdtAttrMappedScope, ProdtAttrScope, Product2, ProductAttributeDefinition, ProductCatalog, ProductCategory, ProductCategoryDisqual, ProductCategoryMedia, ProductCategoryProduct, ProductCategoryQualification, ProductClassification, ProductClassificationAttr, ProductComponentGroup, ProductComponentGrpOverride, ProductConfigFlowAssignment, ProductConfigurationFlow, ProductConfigurationRule, ProductDecompEnrichmentRule, ProductDisqualification, ProductFulfillmentDecompRule, ProductFulfillmentScenario, ProductQualification, ProductRampSegment, ProductRelComponentOverride, ProductUsageGrant, ProductUsageResource, ProductUsageResourcePolicy, Promotion, PromotionLineItemRule, PromotionMarketSegment, PromotionPartyUsage, PromotionQualifier, PromotionSegment, PromotionSegmentBuyerGroup, PromotionSegmentSalesStore, PromotionTarget, PromotionTier, PromptAction, PromptError, QuickText, QuickTextUsage, QuotLineItmUsageRsrcPlcy, QuotLineItmUseRsrcGrant, Quote, QuoteClause, QuoteItemTaxItem, QuoteLineDetail, QuoteLineGroup, QuoteLineItem, QuoteLineItemRecipient, QuoteLineRateAdjustment, QuoteLineRateCardEntry, QuoteRecipientGroup, QuoteRecipientGroupMember, RateAdjustmentByAttribute, RateAdjustmentByTier, RateCard, RateCardEntry, RatingFrequencyPolicy, ReceivedDocument, ReceivedDocumentType, RecordActnSelItemExtrc, RecordAlert, RecordAlertActionableTarget, ReportHierarchyObjectField, ReturnOrder, ReturnOrderItemAdjustment, ReturnOrderItemTax, ReturnOrderLineItem, SalesChannel, SalesContractLine, SalesTransactionType, SavedPaymentMethod, SecurityHealthCheckAlertRecipient, SecurityHealthCheckResult, Seller, SeqPolicySelectionCondition, SequenceGapReconciliation, SequencePolicy, ServiceContract, ServiceResource, SetupDataSynchronization, SfdcPartnerSbscrOffer, SfdcPartnerSbscrOfferItem, Shipment, ShipmentItem, ShippingCarrier, ShippingCarrierMethod, ShippingConfigurationSet, ShippingRateArea, ShippingRateGroup, Site, SlackChannelRelatedRecord, SocialPersona, SocialPost, Solution, StandardShippingRate, StreamingChannel, SvcProcProdCatgProdExtrc, TableauHostMapping, TaxRate, TaxTreatmentItem, TenantConsumptionAlert, TimeSlot, Topic, TransactionJournal, TransactionUsageEntitlement, UnitOfMeasure, UnitOfMeasureClass, UnstructuredStorageSpace, UsageBillingPeriodItem, UsageCmtAssetRelatedObj, UsageCommitmentPolicy, UsageEntitlementAccount, UsageEntitlementBucket, UsageEntitlementEntry, UsageGrantRenewalPolicy, UsageGrantRolloverPolicy, UsageOveragePolicy, UsageRatableSumCmtAssetRt, UsageRatableSummary, UsageResource, UsageResourceBillingPolicy, UsageResourcePolicy, UsageSummary, User, UserEsignVendorIdentifier, UserLicense, UserLocalWebServerIdentity, UserLocationAssignment, UserPrioritizedRecord, UserProvisioningRequest, UserServicePresence, ValTfrm, ValTfrmGrp, VideoCall, VideoCallParticipant, VideoCallRecording, WebCart, WebCartActivityLog, WebCartAdjustmentBasis, WebCartAdjustmentGroup, WebCartCollaborator, WebCartCredit, WebStore, WebStoreBuyerGroup, WebStoreCatalog, WebStoreInventorySource, WebStoreNetwork, WorkOrder, WorkOrderLineItem, WorkPlan, WorkPlanTemplate, WorkPlanTemplateEntry, WorkStep, WorkStepTemplate | Account, AccountBillingAccount, AccountingPeriod, AdAvailabilityViewConfig, Address, AgentWork, AiJobRun, AiJobRunItem, AnalyticsUserAttrFuncTkn, ApprovalSubmission, ApprovalSubmissionDetail, ApprovalWorkItem, ApprovalWorkItemCondition, ApprovalWorkItemCriteria, Assessment, AssessmentDefinition, AssessmentEnvelope, AssessmentEnvelopeItem, AssessmentQuestion, AssessmentQuestionAssignment, AssessmentQuestionResponse, AssessmentQuestionSet, AssessmentQuestionVersion, AssessmentSavedSession, AssessmentSignature, Asset, AssetAction, AssetActionSource, AssetActionSrcPriceAdjustment, AssetContractRelationship, AssetRateAdjustment, AssetRateCardEntry, AssetRelationship, AssetStatePeriod, AssociatedLocation, AsyncOperationTracker, AttrPicklistExcludedValue, AttributeAdjustmentCondition, AttributeBasedAdjRule, AttributeBasedAdjustment, AttributeCategory, AttributeCategoryAttribute, AttributeDefinition, AttributePicklist, AttributePicklistValue, AuditTrailFileExport, AuthFormRequestRecord, AuthorizationForm, AuthorizationFormConsent, AuthorizationFormDataUse, AuthorizationFormText, BatchJob, BatchJobPart, BatchJobPartFailedRecord, BillingAccount, BillingArrangement, BillingArrangementLine, BillingForecast, BillingMilestonePlan, BillingMilestonePlanItem, BillingPolicy, BillingSchedule, BillingScheduleGroup, BillingTreatment, BillingTreatmentItem, BindingObjUsageRsrcPlcy, BindingObjectCustomExt, BindingObjectRateAdjustment, BindingObjectRateCardEntry, BsgRelationship, BundleBasedAdjustment, BusinessBrand, BusinessMilestone, BusinessProfile, BuyerAccount, BuyerGroup, BuyerGroupMember, CalculatedInsightRangeBound, CalculationMatrixActionLog, Campaign, CartAction, CartDeliveryGroupMethodAdj, CartItem, CartItemDetail, CartItemPriceAdjustment, CartRelatedItem, CartTax, CartValidationOutput, Case, CaseComment, CaseParticipant, CaseProceeding, CaseProceedingParticipant, CaseProceedingResult, CaseServiceProcessExtension, ChannelProgram, ChannelProgramLevel, ChannelProgramMember, CollaborationGroup, CollectionPlan, CollectionPlanItem, CollectionPlanReason, CommSubscription, CommSubscriptionChannelType, CommSubscriptionConsent, CommSubscriptionTiming, CommerceConfigRelatedRecord, Contact, ContactPointAddress, ContactPointConsent, ContactPointEmail, ContactPointOttSvc, ContactPointPhone, ContactPointTypeConsent, ContactRequest, ContentDocument, ContentLink, ContentSource, ContentVersion, ContextDefinitionSync, Contract, ContractDocVerContentDoc, ContractDocVersionSection, ContractDocumentReview, ContractDocumentVersion, ContractItemPrice, ContractItemPriceAdjTier, ContractLineItem, ConvEntryRelatedRecordCopy, ConversationApiLog, ConversationApiLogObjSum, ConversationEntryCopy, CostBook, CostBookEntry, Coupon, CouponCodeRedemption, CreditMemo, CreditMemoInvApplication, CreditMemoLine, CreditMemoLineTax, Customer, DataUseLegalBasis, DataUsePurpose, DebitMemo, DebitMemoLine, DebitMemoLineTax, DelegatedAccount, DeliveryEstimationSetup, DevopsActivityLog, DevopsEnvDeployment, DevopsEnvDeploymentMbr, DevopsEnvironment, DevopsRequestInfo, DigitalSignature, Dispute, DisputeItem, DocChkItemValidatedTarget, DocClauseContentTokenTrkg, DocGenerationBatchProcess, DocGenerationQueryResult, DocTemplateSectionCondition, DocumentAuthoredContent, DocumentChecklistItem, DocumentClause, DocumentClauseContentToken, DocumentClauseSet, DocumentDecisionRequirement, DocumentEnvelope, DocumentGenerationProcess, DocumentRecipient, DocumentTemplate, DocumentTemplateContentDoc, DocumentTemplateSection, DocumentTemplateToken, DuplicateRecordItem, DuplicateRecordSet, EmailMessage, EmpUserProvisionProcessErr, EngagementAttendee, EngagementChannelType, EngagementInteraction, EngagementTopic, Entitlement, EntitlementContact, EntityMilestone, ExpressionFilter, ExpressionFilterCriteria, ExpressionSetConstraintObj, ExternalEventMapping, ExtlRecShrStagedRecord, FlowOrchestrationInstance, FlowOrchestrationVersion, FulfillmentFalloutRule, FulfillmentOrder, FulfillmentOrderItemAdjustment, FulfillmentOrderItemTax, FulfillmentOrderLineItem, FulfillmentStep, FulfillmentStepDefinition, FulfillmentStepDefinitionGroup, FulfillmentStepDependencyDef, FulfillmentStepJeopardyRule, FulfillmentTaskAssignmentRule, FulfillmentWorkspace, FulfillmentWorkspaceItem, GeneralLdgrAcctPrdSummary, GeneralLedgerAccount, GeneralLedgerAcctAsgntRule, GeneralLedgerJrnlEntryRule, GeneratedDocument, GeneratedDocumentSection, GeoCountry, GeoState, GoalAssignment, GoalDefinition, Idea, Image, IndexRate, Individual, InfoAuthRequestForm, InfoAuthorizationRequest, IntegrationProviderDcsnRqmt, IntegrationProviderExecution, InvBatchDraftToPostedRun, InventoryItemReservation, InventoryReservation, Invoice, InvoiceBatchRun, InvoiceBatchRunCriteria, InvoiceBatchRunRecovery, InvoiceDocument, InvoiceLine, InvoiceLineRelationship, InvoiceLineTax, Knowledge__ka, Knowledge__kav, Lead, LegalEntyAccountingPeriod, LinkedArticle, LiveAgentSession, LiveChatTranscript, LiveChatTranscriptEvent, Location, LocationGroup, LocationGroupAssignment, LocationShippingCarrierMethod, LocationTrustMeasure, Macro, MacroInstruction, MacroUsage, ManagedContentVariant, MerchAccPaymentMethodSet, MerchAccPaymentMethodType, MerchantAccount, MessagingSessionClient, MultipartyInfoAuthRequest, ObjectStateActionDefinition, ObjectStateDefinition, ObjectStateTransition, ObjectStateTransitionAction, ObjectStateValue, Obligation, OmniComponentErrorLog, OmniGlobalAutoNumber, OmniProcessAsmtQuestionVer, OperatingHours, OperatingHoursHoliday, Opportunity, OpportunityRelatedDeleteLog, Order, OrderAction, OrderAdjustmentGroup, OrderChgReasonCategMap, OrderDeliveryGroup, OrderDeliveryMethod, OrderItem, OrderItemAdjustmentLineItem, OrderItemDetail, OrderItemGroup, OrderItemRateAdjustment, OrderItemRateCardEntry, OrderItemRecipient, OrderItemRelationship, OrderItemTaxLineItem, OrderItemUsageRsrcGrant, OrderItemUsageRsrcPlcy, OrderSummary, OrderSummaryAdditionalInfo, OrderSummaryRoutingSchedule, OrgMetricScanSummary, Organization, OutboundEngagementTemplate, OutboundEngmtContentRsrc, PartnerFundAllocation, PartnerFundClaim, PartnerFundRequest, PartnerMarketingBudget, PartyConsent, PaymentAdviceInvoiceRecile, PaymentAdviceReconciliation, PaymentCreditLinePayment, PaymentCreditTransaction, PaymentLink, PaymentSchedule, PaymentScheduleItem, PendingServiceRouting, PersonLifeEvent, PickTicket, PickTicketAssignment, PickTicketProduct, PriceBookEntryDerivedPrice, PriceBookRateCard, PriceRevisionPolicy, PricingAdjBatchJob, PricingAdjBatchJobLog, PricingApiExecution, PricingProcessExecution, ProcessException, ProdtAttrMappedScope, ProdtAttrScope, Product2, ProductAttributeDefinition, ProductCatalog, ProductCategory, ProductCategoryDisqual, ProductCategoryMedia, ProductCategoryProduct, ProductCategoryQualification, ProductClassification, ProductClassificationAttr, ProductComponentGroup, ProductComponentGrpOverride, ProductConfigFlowAssignment, ProductConfigurationFlow, ProductConfigurationRule, ProductDecompEnrichmentRule, ProductDisqualification, ProductFulfillmentDecompRule, ProductFulfillmentScenario, ProductQualification, ProductRampSegment, ProductRelComponentOverride, ProductUsageGrant, ProductUsageResource, ProductUsageResourcePolicy, Promotion, PromotionLineItemRule, PromotionMarketSegment, PromotionPartyUsage, PromotionQualifier, PromotionSegment, PromotionSegmentBuyerGroup, PromotionSegmentSalesStore, PromotionTarget, PromotionTier, PromptAction, PromptError, QuickText, QuickTextUsage, QuotLineItmUsageRsrcPlcy, QuotLineItmUseRsrcGrant, Quote, QuoteClause, QuoteLineDetail, QuoteLineGroup, QuoteLineItem, QuoteLineItemRecipient, QuoteLineRateAdjustment, QuoteLineRateCardEntry, QuoteRecipientGroup, QuoteRecipientGroupMember, RateAdjustmentByAttribute, RateAdjustmentByTier, RateCard, RateCardEntry, RatingFrequencyPolicy, ReceivedDocument, ReceivedDocumentType, RecordActnSelItemExtrc, RecordAlert, RecordAlertActionableTarget, ReportHierarchyObjectField, ReturnOrder, ReturnOrderItemAdjustment, ReturnOrderItemTax, ReturnOrderLineItem, SalesChannel, SalesContractLine, SalesTransactionType, SavedPaymentMethod, SecurityHealthCheckAlertRecipient, SecurityHealthCheckResult, Seller, SeqPolicySelectionCondition, SequenceGapReconciliation, SequencePolicy, ServiceContract, ServiceResource, SetupDataSynchronization, SfdcPartnerSbscrOffer, SfdcPartnerSbscrOfferItem, Shipment, ShipmentItem, ShippingCarrier, ShippingCarrierMethod, ShippingConfigurationSet, ShippingRateArea, ShippingRateGroup, Site, SlackChannelRelatedRecord, SocialPersona, SocialPost, Solution, StandardShippingRate, StreamingChannel, SvcProcProdCatgProdExtrc, TableauHostMapping, TaxRate, TaxTreatmentItem, TenantConsumptionAlert, TimeSlot, Topic, TransactionJournal, TransactionUsageEntitlement, UnitOfMeasure, UnitOfMeasureClass, UnstructuredStorageSpace, UsageBillingPeriodItem, UsageCmtAssetRelatedObj, UsageCommitmentPolicy, UsageEntitlementAccount, UsageEntitlementBucket, UsageEntitlementEntry, UsageGrantRenewalPolicy, UsageGrantRolloverPolicy, UsageOveragePolicy, UsageRatableSumCmtAssetRt, UsageRatableSummary, UsageResource, UsageResourceBillingPolicy, UsageResourcePolicy, UsageSummary, User, UserEsignVendorIdentifier, UserLicense, UserLocalWebServerIdentity, UserLocationAssignment, UserPrioritizedRecord, UserProvisioningRequest, UserServicePresence, ValTfrm, ValTfrmGrp, VideoCall, VideoCallParticipant, VideoCallRecording, WebCart, WebCartActivityLog, WebCartAdjustmentBasis, WebCartAdjustmentGroup, WebCartCollaborator, WebCartCredit, WebStore, WebStoreBuyerGroup, WebStoreCatalog, WebStoreInventorySource, WebStoreNetwork, WorkOrder, WorkOrderLineItem, WorkPlan, WorkPlanTemplate, WorkPlanTemplateEntry, WorkStep, WorkStepTemplate |
| `RelatedRecordId` | relationshipType | (none) | Lookup |
| `SubmittedById` | relationshipType | (none) | Lookup |

### Asset
Domain: Transaction Management | ERD fields: 70 | Org fields: 57

**ERD fields not found in org (10):**

- `AssetTypeId`
- `Availability`
- `AverageUptimePerDay`
- `QuantityIncreasePricingType`
- `Reliability`
- `RenewalPricingType`
- `SumDowntime`
- `SumUnplannedDowntime`
- `UptimeRecordEnd`
- `UptimeRecordStart`

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | double | datetime |
| `LocationId` | relationshipType | (none) | Lookup |

### AssetAction
Domain: Transaction Management | ERD fields: 32 | Org fields: 32

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssetId` | relationshipType | (none) | Lookup |

### AssetActionSource
Domain: Transaction Management | ERD fields: 36 | Org fields: 36

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `PricebookEntryId` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |
| `ProrationPolicyId` | relationshipType | (none) | Lookup |
| `TaxTreatmentId` | relationshipType | (none) | Lookup |

### AssetActionSrcPriceAdjustment
Domain: Transaction Management | ERD fields: 11 | Org fields: 9

**ERD fields not found in org (2):**

- `LastReferencedDate`
- `LastViewedDate`

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AppliedPriceAdjustmentDate` | properties | Filter, Sort | Create, Filter, Sort |
| `AssetActionSourceId` | properties | Filter, Group, Sort | Create, Filter, Group, Sort |
| `AssetActionSourceId` | relationshipType | Master-Detail | Lookup |
| `AssetId` | relationshipType | (none) | Lookup |
| `PriceAdjustmentCauseId` | properties | Filter, Group, Sort | Create, Filter, Group, Sort |
| `PriceAdjustmentCauseId` | relationshipType | (none) | Lookup |
| `PriceAdjustmentSource` | properties | Filter, Group, Nillable, Restricted picklist, Sort | Create, Filter, Group, Nillable, Restricted picklist, Sort |
| `PrioritySequence` | properties | Filter, Group, Nillable, Sort | Create, Filter, Group, Nillable, Sort |

### AssetContractRelationship
Domain: Transaction Management | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### AssetFulfillmentDecomp
Domain: Dynamic Revenue Orchestrator | ERD fields: 10 | Org fields: 9

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `FulfillmentSourceAssetId` | relationshipType | (none) | Lookup |
| `FulfillmentTargetAssetId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |

### AssetRateAdjustment
Domain: Transaction Management | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssetRateCardEntryId` | relationshipType | Master-Detail | Lookup |

### AssetRateCardEntry
Domain: Transaction Management | ERD fields: 13 | Org fields: 12

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssetId` | relationshipType | (none) | Lookup |
| `BindingObjectId` | relationshipType | (none) | Lookup |
| `RateCardEntryId` | relationshipType | (none) | Lookup |
| `RateCardId` | relationshipType | (none) | Lookup |
| `RateUnitOfMeasureId` | relationshipType | (none) | Lookup |

### AssetRelationship
Domain: Transaction Management | ERD fields: 17 | Org fields: 15

**ERD fields not found in org (1):**

- `ProductRelatedComponent`

### AssetStatePeriod
Domain: Transaction Management | ERD fields: 23 | Org fields: 22

**ERD fields not found in org (1):**

- `PriceRevisionPolicy`

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BindingInstanceTargetId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |

### AssetStatePeriodAttribute
Domain: Transaction Management | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssetStatePeriodId` | relationshipType | Master-Detail | Lookup |
| `AttributePicklistValueId` | relationshipType | (none) | Lookup |

### AssetTokenEvent
Domain: Transaction Management | ERD fields: 13 | Org fields: 13

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssetId` | relationshipType | (none) | Lookup |

### AttrPicklistExcludedValue
Domain: Product Catalog Management | ERD fields: 7 | Org fields: 5

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeId` | relationshipType | (none) | Lookup |
| `AttributePicklistValueId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### AttributeAdjustmentCondition
Domain: Salesforce Pricing | ERD fields: 14 | Org fields: 14

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `ProductId` | relationshipType | (none) | Lookup |

### AttributeBasedAdjRule
Domain: Salesforce Pricing | ERD fields: 6 | Org fields: 5

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### AttributeBasedAdjustment
Domain: Salesforce Pricing | ERD fields: 18 | Org fields: 17

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeBasedAdjRuleId` | relationshipType | (none) | Lookup |
| `PriceAdjustmentScheduleId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |

### AttributeCategory
Domain: Product Catalog Management | ERD fields: 6 | Org fields: 5

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### AttributeDefinition
Domain: Product Catalog Management | ERD fields: 17 | Org fields: 16

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |
| `PicklistId` | relationshipType | (none) | Lookup |

### AttributePicklist
Domain: Product Catalog Management | ERD fields: 9 | Org fields: 7

**ERD fields not found in org (1):**

- `Code`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |

### BillingArrangement
Domain: Billing | ERD fields: 8 | Org fields: 7

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### BillingArrangementLine
Domain: Billing | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |
| `BillingAccountId` | relationshipType | Master-Detail | Lookup |
| `BillingArrangementId` | relationshipType | (none) | Lookup |

### BillingBatchFilterCriteria
Domain: Billing | ERD fields: 14 | Org fields: 14

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BatchCriteriaId` | relationshipType | (none) | Lookup |

### BillingBatchScheduler
Domain: Billing | ERD fields: 25 | Org fields: 24

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |
| `RunCriteriaId` | relationshipType | (none) | Lookup |

### BillingMilestonePlan
Domain: Billing | ERD fields: 10 | Org fields: 10

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingTreatmentId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |

### BillingMilestonePlanItem
Domain: Billing | ERD fields: 20 | Org fields: 20

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingMilestonePlanId` | relationshipType | Master-Detail | Lookup |
| `BillingScheduleGroupId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | date | datetime |

### BillingPeriodItem
Domain: Billing | ERD fields: 16 | Org fields: 16

**ERD fields whose metadata disagrees with the org (7):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingScheduleGroupId` | relationshipType | (none) | Lookup |
| `BillingScheduleId` | relationshipType | Master-Detail | Lookup |
| `InvoiceBatchRunId` | relationshipType | (none) | Lookup |
| `InvoiceId` | relationshipType | (none) | Lookup |
| `InvoiceLineId` | relationshipType | (none) | Lookup |
| `RelatedMilestonePlanItemId` | relationshipType | (none) | Lookup |
| `RelatedUsageBillPeriodItemId` | relationshipType | (none) | Lookup |

### BillingPolicy
Domain: Billing | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DefaultBillingTreatmentId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |

### BillingSchedule
Domain: Billing | ERD fields: 61 | Org fields: 61

**ERD fields whose metadata disagrees with the org (12):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingAccountId` | relationshipType | (none) | Lookup |
| `BillingMilestonePlanId` | relationshipType | (none) | Lookup |
| `BillingScheduleGroupId` | relationshipType | Master-Detail | Lookup |
| `BillingTreatmentItemId` | relationshipType | (none) | Lookup |
| `InvBatchDraftToPostedRunId` | relationshipType | (none) | Lookup |
| `InvoiceBatchRunId` | relationshipType | (none) | Lookup |
| `OriginalBillingScheduleId` | relationshipType | (none) | Lookup |
| `ReferenceEntityId` | relationshipType | (none) | Lookup |
| `ReferenceEntityItemId` | relationshipType | (none) | Lookup |
| `SegmentType` | type | picklist | string |
| `TaxTreatmentId` | relationshipType | (none) | Lookup |
| `UnitOfMeasureId` | relationshipType | (none) | Lookup |

### BillingScheduleGroup
Domain: Billing | ERD fields: 65 | Org fields: 64

**ERD fields whose metadata disagrees with the org (15):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AnchorProdtBillingSchdGrpId` | relationshipType | (none) | Lookup |
| `BillToContactId` | relationshipType | (none) | Lookup |
| `BillingAccountId` | relationshipType | (none) | Lookup |
| `BillingArrangementId` | relationshipType | (none) | Lookup |
| `BillingTreatmentId` | relationshipType | (none) | Lookup |
| `BindingInstanceId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `PaymentTermId` | relationshipType | (none) | Lookup |
| `Product2Id` | relationshipType | (none) | Lookup |
| `ProrationPolicyId` | relationshipType | (none) | Lookup |
| `ReferenceEntityId` | relationshipType | (none) | Lookup |
| `ReferenceRecordId` | relationshipType | (none) | Lookup |
| `SavedPaymentMethodId` | relationshipType | (none) | Lookup |
| `TaxTreatmentId` | relationshipType | (none) | Lookup |

### BillingTreatment
Domain: Billing | ERD fields: 11 | Org fields: 10

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingPolicyId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |

### BillingTreatmentItem
Domain: Billing | ERD fields: 19 | Org fields: 18

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingTreatmentId` | relationshipType | (none) | Lookup |

### BindingObjectCustomExt
Domain: Rate Management | ERD fields: 4 | Org fields: 3

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### BindingObjectRateAdjustment
Domain: Rate Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BindingObjectRateCardEntryId` | relationshipType | Master-Detail | Lookup |
| `LastViewedDate` | type | double | datetime |

### BindingObjectRateCardEntry
Domain: Rate Management | ERD fields: 15 | Org fields: 15

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BindingObjectId` | relationshipType | (none) | Lookup |

### BsgRelationship
Domain: Billing | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssociatedBsgId` | relationshipType | (none) | Lookup |
| `MainBsgId` | relationshipType | (none) | Lookup |
| `ProductRelationshipTypeId` | relationshipType | (none) | Lookup |

### BundleBasedAdjustment
Domain: Salesforce Pricing | ERD fields: 19 | Org fields: 18

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `ParentProductId` | relationshipType | (none) | Lookup |

### ContractItemPrice
Domain: Salesforce Pricing | ERD fields: 15 | Org fields: 14

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ContractId` | relationshipType | Master-Detail | Lookup |
| `LastViewedDate` | type | currency | datetime |

### ContractItemPriceAdjTier
Domain: Transaction Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ContractItemPriceId` | relationshipType | (none) | Lookup |

### ContractItemPriceHistory
Domain: Transaction Management | ERD fields: 6 | Org fields: 5

**ERD fields not found in org (1):**

- `LastReferencedDate`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ContractItemPriceId` | relationshipType | (none) | Lookup |

### ContractLineItem
Domain: Transaction Management | ERD fields: 20 | Org fields: 20

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ServiceContractId` | relationshipType | (none) | Lookup |

### CostBook
Domain: Salesforce Pricing | ERD fields: 7 | Org fields: 6

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### CostBookEntry
Domain: Salesforce Pricing | ERD fields: 10 | Org fields: 9

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CostBookId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |

### CreditMemo
Domain: Billing | ERD fields: 50 | Org fields: 49

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillToContactId` | relationshipType | (none) | Lookup |
| `BillingAccountId` | relationshipType | (none) | Lookup |
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `ReferenceEntityId` | relationshipType | (none) | Lookup |

### CreditMemoAddressGroup
Domain: Billing | ERD fields: 13 | Org fields: 13

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CreditMemoId` | relationshipType | Master-Detail | Lookup |

### CreditMemoInvApplication
Domain: Billing | ERD fields: 18 | Org fields: 17

**ERD fields not found in org (1):**

- `LastViewedDate`

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssociatedLineId` | relationshipType | (none) | Lookup |
| `CreditMemoId` | relationshipType | (none) | Lookup |
| `InvoiceId` | relationshipType | Master-Detail | Lookup |

### CreditMemoLine
Domain: Billing | ERD fields: 46 | Org fields: 46

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingAddressId` | relationshipType | (none) | Lookup |

### CreditMemoLineInvoiceLine
Domain: Billing | ERD fields: 18 | Org fields: 18

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CreditMemoLineId` | relationshipType | (none) | Lookup |
| `InvoiceLineId` | relationshipType | Master-Detail | Lookup |
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `RelatedCrMemoLineInvcLineId` | relationshipType | (none) | Lookup |

### CreditMemoLineTax
Domain: Billing | ERD fields: 27 | Org fields: 20

**ERD fields not found in org (7):**

- `CorpCrcyCnvTaxAmount`
- `CorporateCurrencyCvsnDate`
- `CorporateCurrencyCvsnRate`
- `CorporateCurrencyIsoCode`
- `FuncCrcyCnvTaxAmount`
- `FunctionalCurrencyCvsnRate`
- `FunctionalCurrencyIsoCode`

**ERD fields whose metadata disagrees with the org (8):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingAddressId` | relationshipType | (none) | Lookup |
| `CreditMemoLineId` | relationshipType | Master-Detail | Lookup |
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `ReferenceEntityItemId` | relationshipType | (none) | Lookup |
| `ShipFromAddressId` | relationshipType | (none) | Lookup |
| `ShippingAddressId` | relationshipType | (none) | Lookup |
| `TaxTreatmentId` | relationshipType | (none) | Lookup |

### DebitMemo
Domain: Billing | ERD fields: 29 | Org fields: 29

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |

### DebitMemoAddress
Domain: Billing | ERD fields: 13 | Org fields: 13

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DebitMemoId` | relationshipType | Master-Detail | Lookup |

### DebitMemoLine
Domain: Billing | ERD fields: 31 | Org fields: 31

**ERD fields whose metadata disagrees with the org (8):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingAddressId` | relationshipType | (none) | Lookup |
| `DebitMemoId` | relationshipType | Master-Detail | Lookup |
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `Product2Id` | relationshipType | (none) | Lookup |
| `ReferenceRecordId` | relationshipType | (none) | Lookup |
| `ShippingAddressId` | relationshipType | (none) | Lookup |
| `TaxTreatmentId` | relationshipType | (none) | Lookup |

### DebitMemoLineTax
Domain: Billing | ERD fields: 18 | Org fields: 17

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingAddressId` | relationshipType | (none) | Lookup |

### DisputeItem
Domain: Billing (Core Object) | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `InvoiceLineId` | relationshipType | (none) | Lookup |

### ExpressionSetConstraintObj
Domain: Product Configurator | ERD fields: 8 | Org fields: 7

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ExpressionSetId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `ReferenceObjectId` | relationshipType | (none) | Lookup |

### FulfillmentAsset
Domain: Dynamic Revenue Orchestrator | ERD fields: 12 | Org fields: 12

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |

### FulfillmentAssetAttribute
Domain: Dynamic Revenue Orchestrator | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeDefinitionId` | relationshipType | (none) | Lookup |

### FulfillmentAssetRelationship
Domain: Dynamic Revenue Orchestrator | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssociatedFulfillmentAssetId` | relationshipType | (none) | Lookup |
| `MainFulfillmentAssetId` | relationshipType | Master-Detail | Lookup |
| `ProductRelationshipTypeId` | relationshipType | (none) | Lookup |

### FulfillmentFalloutRule
Domain: Dynamic Revenue Orchestrator | ERD fields: 12 | Org fields: 11

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `FalloutQueueId` | relationshipType | (none) | Lookup |

### FulfillmentLineAttribute
Domain: Dynamic Revenue Orchestrator | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeDefinitionId` | relationshipType | (none) | Lookup |
| `AttributePicklistValueId` | relationshipType | (none) | Lookup |
| `FulfillmentOrderLineItemId` | relationshipType | (none) | Lookup |

### FulfillmentLineRel
Domain: Dynamic Revenue Orchestrator | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssociatedFulfillOrderItemId` | relationshipType | (none) | Lookup |
| `FulfillmentOrderId` | relationshipType | (none) | Lookup |
| `MainFulfillmentOrderItemId` | relationshipType | Master-Detail | Lookup |

### FulfillmentLineSourceRel
Domain: Dynamic Revenue Orchestrator | ERD fields: 10 | Org fields: 8

**ERD fields not found in org (1):**

- `SourceLineItem`

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `FulfilmentOrderLineId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `SourceLineItemId` | relationshipType | (none) | Lookup |

### FulfillmentOrderLineItem
Domain: Dynamic Revenue Orchestrator | ERD fields: 41 | Org fields: 41

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `FulfillmentOrderId` | relationshipType | Master-Detail | Lookup |

### FulfillmentPlan
Domain: Dynamic Revenue Orchestrator | ERD fields: 10 | Org fields: 9

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ExecutionUserId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |

### FulfillmentStep
Domain: Dynamic Revenue Orchestrator | ERD fields: 44 | Org fields: 41

**ERD fields not found in org (2):**

- `RequestedCompletionDate`
- `RequestedStartDate`

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CompensatedStepId` | relationshipType | (none) | Lookup |
| `FalloutQueueId` | relationshipType | (none) | Lookup |
| `LastReferencedDate` | type | string | datetime |

### FulfillmentStepDefinition
Domain: Dynamic Revenue Orchestrator | ERD fields: 29 | Org fields: 29

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AmendGroupId` | relationshipType | (none) | Lookup |
| `AssignedToId` | relationshipType | (none) | Lookup |
| `CancelledGroupId` | relationshipType | (none) | Lookup |

### FulfillmentStepDefinitionGroup
Domain: Dynamic Revenue Orchestrator | ERD fields: 5 | Org fields: 4

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### FulfillmentStepDependency
Domain: Dynamic Revenue Orchestrator | ERD fields: 5 | Org fields: 5

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DependencyDefinitionId` | relationshipType | (none) | Lookup |
| `DependentStepId` | relationshipType | (none) | Lookup |
| `DependsOnStepId` | relationshipType | (none) | Lookup |

### FulfillmentStepDependencyDef
Domain: Dynamic Revenue Orchestrator | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DependsOnStepDefinitionId` | relationshipType | (none) | Lookup |
| `FulfillmentStepDefinitionId` | relationshipType | Master-Detail | Lookup |

### FulfillmentStepJeopardyRule
Domain: Dynamic Revenue Orchestrator | ERD fields: 11 | Org fields: 10

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### FulfillmentStepSource
Domain: Dynamic Revenue Orchestrator | ERD fields: 5 | Org fields: 5

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `SourceLineItemId` | relationshipType | (none) | Lookup |

### FulfillmentTaskAssignmentRule
Domain: Dynamic Revenue Orchestrator | ERD fields: 10 | Org fields: 10

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ConditionId` | relationshipType | (none) | Lookup |
| `DestinationId` | relationshipType | (none) | Lookup |

### FulfillmentWorkspace
Domain: Dynamic Revenue Orchestrator | ERD fields: 4 | Org fields: 4

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### FulfillmentWorkspaceItem
Domain: Dynamic Revenue Orchestrator | ERD fields: 5 | Org fields: 4

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `FulfillmentStepDefinitionGroupId` | relationshipType | (none) | Lookup |
| `FulfillmentWorkspaceId` | relationshipType | (none) | Lookup |

### GeneralLdgrAcctPrdSummary
Domain: Billing | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `GeneralLedgerAccountId` | relationshipType | Master-Detail | Lookup |
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |

### GeneralLedgerAccount
Domain: Billing | ERD fields: 12 | Org fields: 10

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |

### GeneralLedgerAcctAsgntRule
Domain: Billing | ERD fields: 13 | Org fields: 12

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CreditGeneralLedgerAccountId` | relationshipType | (none) | Lookup |
| `DebitGeneralLedgerAccountId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |

### GeneralLedgerJrnlEntryRule
Domain: Billing | ERD fields: 7 | Org fields: 6

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CreditGeneralLedgerAccountId` | relationshipType | (none) | Lookup |
| `DebitGeneralLedgerAccountId` | relationshipType | (none) | Lookup |
| `GeneralLedgerAcctAsgntRuleId` | relationshipType | (none) | Lookup |

### InvBatchDraftToPostedRun
Domain: Billing | ERD fields: 14 | Org fields: 14

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `InvoiceBatchRunId` | relationshipType | (none) | Lookup |

### Invoice
Domain: Billing | ERD fields: 71 | Org fields: 70

**ERD fields whose metadata disagrees with the org (12):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillToContactId` | relationshipType | (none) | Lookup |
| `BillingAccountId` | relationshipType | (none) | Lookup |
| `BillingArrangementId` | relationshipType | (none) | Lookup |
| `InvBatchDraftToPostedRunId` | relationshipType | (none) | Lookup |
| `InvoiceBatchRunId` | relationshipType | (none) | Lookup |
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `PaymentTermId` | relationshipType | (none) | Lookup |
| `ReferenceEntityId` | relationshipType | (none) | Lookup |
| `SavedPaymentMethodId` | relationshipType | (none) | Lookup |
| `SequencePolicyId` | relationshipType | (none) | Lookup |

### InvoiceAddressGroup
Domain: Billing | ERD fields: 11 | Org fields: 11

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `InvoiceId` | relationshipType | (none) | Lookup |

### InvoiceBatchRun
Domain: Billing | ERD fields: 38 | Org fields: 37

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingBatchSchedulerId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |

### InvoiceBatchRunCriteria
Domain: Billing | ERD fields: 16 | Org fields: 15

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |

### InvoiceBatchRunRecovery
Domain: Billing | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `InvoiceBatchRunId` | relationshipType | Master-Detail | Lookup |

### InvoiceDocument
Domain: Billing | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ContentDocumentId` | relationshipType | (none) | Lookup |
| `DocumentGenerationProcessId` | relationshipType | (none) | Lookup |
| `InvoiceId` | relationshipType | Master-Detail | Lookup |

### InvoiceLine
Domain: Billing | ERD fields: 61 | Org fields: 61

**ERD fields whose metadata disagrees with the org (13):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingAddressId` | relationshipType | (none) | Lookup |
| `BillingScheduleGroupId` | relationshipType | (none) | Lookup |
| `BillingScheduleId` | relationshipType | (none) | Lookup |
| `GroupReferenceEntityItemId` | relationshipType | (none) | Lookup |
| `InvoiceId` | relationshipType | Master-Detail | Lookup |
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `ParentInvoiceLineId` | relationshipType | (none) | Lookup |
| `Product2Id` | relationshipType | (none) | Lookup |
| `ReferenceEntityItemId` | relationshipType | (none) | Lookup |
| `ShippingAddressId` | relationshipType | (none) | Lookup |
| `TaxTreatmentId` | relationshipType | (none) | Lookup |
| `UnitOfMeasureId` | relationshipType | (none) | Lookup |

### InvoiceLineRelationship
Domain: Billing | ERD fields: 10 | Org fields: 10

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssociatedInvoiceLineId` | relationshipType | (none) | Lookup |
| `InvoiceId` | relationshipType | (none) | Lookup |
| `MainInvoiceLineId` | relationshipType | Master-Detail | Lookup |
| `ProductRelationshipTypeId` | relationshipType | (none) | Lookup |

### InvoiceLineTax
Domain: Billing | ERD fields: 26 | Org fields: 23

**ERD fields not found in org (3):**

- `CorpCrcyCnvTaxAmount`
- `CorporateCurrencyCvsnDate`
- `CorporateCurrencyCvsnRate`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingAddressId` | relationshipType | (none) | Lookup |

### LegalEntity
Domain: Billing | ERD fields: 18 | Org fields: 17

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `EmailTemplateId` | relationshipType | (none) | Lookup |

### LegalEntyAccountingPeriod
Domain: Billing | ERD fields: 13 | Org fields: 12

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |

### OrderDeliveryMethod
Domain: Transaction Management | ERD fields: 11 | Org fields: 10

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |

### OrderItem
Domain: Transaction Management (Core Object) | ERD fields: 94 | Org fields: 92

**ERD fields not found in org (2):**

- `BillingFrequency`
- `TotalAdjustmentDistAmount`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OrderId` | relationshipType | Master-Detail | Lookup |

### OrderItemAttribute
Domain: Transaction Management | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeDefinitionId` | relationshipType | (none) | Lookup |

### OrderItemGroup
Domain: Transaction Management | ERD fields: 23 | Org fields: 23

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ParentOrderItemGroupId` | relationshipType | (none) | Lookup |

### OrderItemRateAdjustment
Domain: Transaction Management | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OrderItemRateCardEntryId` | relationshipType | (none) | Lookup |

### OrderItemRateCardEntry
Domain: Transaction Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OrderItemId` | relationshipType | Master-Detail | Lookup |
| `RateCardEntryId` | relationshipType | (none) | Lookup |
| `RateCardId` | relationshipType | (none) | Lookup |
| `RateUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### OrderItemUsageRsrcGrant
Domain: Transaction Management | ERD fields: 11 | Org fields: 11

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OrderItemId` | relationshipType | Master-Detail | Lookup |
| `ProductUsageGrantId` | relationshipType | (none) | Lookup |
| `TokenResourceId` | relationshipType | (none) | Lookup |
| `UsageGrantRefreshPolicyId` | relationshipType | (none) | Lookup |
| `UsageGrantRolloverPolicyId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### OrderItemUsageRsrcPlcy
Domain: Transaction Management | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OrderItemId` | relationshipType | Master-Detail | Lookup |
| `ProductUsageResourcePolicyId` | relationshipType | (none) | Lookup |
| `RatingFrequencyPolicyId` | relationshipType | (none) | Lookup |
| `UsageAggregationPolicyId` | relationshipType | (none) | Lookup |
| `UsageCommitmentPolicyId` | relationshipType | (none) | Lookup |

### Payment
Domain: Billing (Core Object) | ERD fields: 58 | Org fields: 57

**ERD fields not found in org (1):**

- `LegalEntityAccountingPeriod`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |

### PaymentBatchRun
Domain: Billing | ERD fields: 16 | Org fields: 14

**ERD fields not found in org (2):**

- `TotalLiabilitiesAmount`
- `TotalRevenueAmount`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BillingBatchSchedulerId` | relationshipType | (none) | Lookup |

### PaymentLineInvoice
Domain: Billing (Core Object) | ERD fields: 20 | Org fields: 20

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LegalEntityId` | relationshipType | (none) | Lookup |

### PaymentLineInvoiceLine
Domain: Billing | ERD fields: 22 | Org fields: 22

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |
| `InvoiceLineId` | relationshipType | (none) | Lookup |

### PaymentRetryRule
Domain: Billing | ERD fields: 12 | Org fields: 12

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `PaymentGatewayId` | relationshipType | (none) | Lookup |

### PaymentSchedule
Domain: Billing | ERD fields: 22 | Org fields: 21

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CollectionPlanItemId` | relationshipType | (none) | Lookup |
| `DefaultPaymentAccountId` | relationshipType | (none) | Lookup |
| `DefaultPaymentMethodId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `ReferenceEntityId` | relationshipType | (none) | Lookup |

### PaymentScheduleItem
Domain: Billing | ERD fields: 28 | Org fields: 28

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastPaymentGatewayLogId` | relationshipType | (none) | Lookup |
| `PaymentAccountId` | relationshipType | (none) | Lookup |
| `PaymentBatchRunId` | relationshipType | (none) | Lookup |
| `PaymentId` | relationshipType | (none) | Lookup |
| `PaymentMethodId` | relationshipType | (none) | Lookup |

### PaymentSchedulePolicy
Domain: Billing | ERD fields: 9 | Org fields: 8

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DefaultTreatmentId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### PaymentScheduleTreatment
Domain: Billing | ERD fields: 12 | Org fields: 11

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |
| `PaymentSchedulePolicyId` | relationshipType | (none) | Lookup |

### PaymentTerm
Domain: Billing | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### PaymentTermItem
Domain: Billing | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `PaymentTermId` | relationshipType | Master-Detail | Lookup |

### PriceAdjustmentSchedule
Domain: Salesforce Pricing | ERD fields: 14 | Org fields: 12

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |
| `Pricebook2Id` | relationshipType | (none) | Lookup |

### PriceAdjustmentTier
Domain: Salesforce Pricing | ERD fields: 18 | Org fields: 17

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | double | datetime |

### PriceBookEntryDerivedPrice
Domain: Salesforce Pricing | ERD fields: 15 | Org fields: 13

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ContributingProductId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `PricebookEntryId` | relationshipType | (none) | Lookup |
| `PricebookId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |

### PriceRevisionPolicy
Domain: Salesforce Pricing | ERD fields: 9 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |

### Pricebook2
Domain: Salesforce Pricing | ERD fields: 12 | Org fields: 11

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### PricebookEntry
Domain: Salesforce Pricing | ERD fields: 11 | Org fields: 10

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `Pricebook2Id` | relationshipType | (none) | Lookup |
| `Product2Id` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |

### PricingAdjBatchJob
Domain: Salesforce Pricing | ERD fields: 15 | Org fields: 14

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |

### PricingAdjBatchJobLog
Domain: Salesforce Pricing | ERD fields: 10 | Org fields: 10

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `PricingAdjBatchJobId` | relationshipType | (none) | Lookup |

### PricingProcessExecution
Domain: Salesforce Pricing | ERD fields: 10 | Org fields: 8

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | textarea | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### ProdtDecompEnrchVarMap
Domain: Dynamic Revenue Orchestrator | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeDefinitionId` | relationshipType | (none) | Lookup |
| `ProductDecompEnrichmentRuleId` | relationshipType | (none) | Lookup |

### ProductAttributeDefinition
Domain: Product Catalog Management | ERD fields: 29 | Org fields: 28

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeCategoryId` | relationshipType | (none) | Lookup |
| `AttributeDefinitionId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |
| `Product2Id` | relationshipType | (none) | Lookup |

### ProductCategoryDisqual
Domain: Product Catalog Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CategoryId` | relationshipType | (none) | Lookup |

### ProductCategoryProduct
Domain: Product Catalog Management | ERD fields: 9 | Org fields: 6

**ERD fields not found in org (2):**

- `LastReferencedDate`
- `LastViewedDate`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ProductId` | relationshipType | (none) | Lookup |

### ProductCategoryQualification
Domain: Product Catalog Management | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CategoryId` | relationshipType | (none) | Lookup |

### ProductConfigurationFlow
Domain: Product Configurator | ERD fields: 14 | Org fields: 13

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |

### ProductConfigurationRule
Domain: Product Configurator | ERD fields: 14 | Org fields: 13

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### ProductDecompEnrichmentRule
Domain: Dynamic Revenue Orchestrator | ERD fields: 18 | Org fields: 18

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CalculationDefinitionId` | relationshipType | (none) | Lookup |
| `DecompositionRuleId` | relationshipType | Parent-child | Lookup |
| `DestinationAttributeDefinitionId` | relationshipType | (none) | Lookup |
| `ListMappingGroupId` | relationshipType | (none) | Lookup |
| `SourceAttributeDefinitionId` | relationshipType | (none) | Lookup |

### ProductDisqualification
Domain: Product Catalog Management | ERD fields: 10 | Org fields: 10

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ParentProductId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |
| `RootProductId` | relationshipType | (none) | Lookup |

### ProductFulfillmentDecompRule
Domain: Dynamic Revenue Orchestrator | ERD fields: 13 | Org fields: 12

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `SourceProductClassificationId` | relationshipType | (none) | Lookup |

### ProductFulfillmentScenario
Domain: Dynamic Revenue Orchestrator | ERD fields: 15 | Org fields: 14

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### ProductQualification
Domain: Product Catalog Management | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ParentProductId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |
| `RootProductId` | relationshipType | (none) | Lookup |

### ProductRelatedComponent
Domain: Product Catalog Management | ERD fields: 24 | Org fields: 23

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ParentProductId` | relationshipType | (none) | Lookup |
| `ProductComponentGroupId` | relationshipType | (none) | Lookup |
| `ProductRelationshipTypeId` | relationshipType | (none) | Lookup |

### ProductSellingModel
Domain: Salesforce Pricing | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### ProductSellingModelOption
Domain: Salesforce Pricing | ERD fields: 11 | Org fields: 7

**ERD fields not found in org (3):**

- `Increment`
- `Maximum`
- `Minimum`

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | int | datetime |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |

### ProductUsageGrant
Domain: Usage Management | ERD fields: 23 | Org fields: 22

**ERD fields whose metadata disagrees with the org (8):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | picklist | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |
| `ProductUsageResourceId` | relationshipType | (none) | Lookup |
| `RenewalPolicyId` | relationshipType | (none) | Lookup |
| `RolloverPolicyId` | relationshipType | (none) | Lookup |
| `UnitOfMeasureClassId` | relationshipType | (none) | Lookup |
| `UnitOfMeasureId` | relationshipType | (none) | Lookup |

### ProductUsageResourcePolicy
Domain: Usage Management | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ProductSellingModelId` | relationshipType | (none) | Lookup |
| `ProductUsageResourceId` | relationshipType | Master-Detail | Lookup |
| `RatingFrequencyPolicyId` | relationshipType | (none) | Lookup |
| `UsageAggregationPolicyId` | relationshipType | (none) | Lookup |

### ProrationPolicy
Domain: Salesforce Pricing | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### PymtSchdDistributionMethod
Domain: Billing | ERD fields: 7 | Org fields: 6

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### QuotLineItmUsageRsrcPlcy
Domain: Transaction Management | ERD fields: 11 | Org fields: 11

**ERD fields whose metadata disagrees with the org (8):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `ProductUsageResourcePolicyId` | relationshipType | (none) | Lookup |
| `QuoteLineItemId` | relationshipType | Master-Detail | Lookup |
| `RatingFrequencyPolicyId` | relationshipType | (none) | Lookup |
| `UsageAggregationPolicyId` | relationshipType | (none) | Lookup |
| `UsageCommitmentPolicyId` | relationshipType | (none) | Lookup |
| `UsageOveragePolicyId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### QuotLineItmUseRsrcGrant
Domain: Transaction Management | ERD fields: 13 | Org fields: 13

**ERD fields whose metadata disagrees with the org (7):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | properties | Autonumber, Defaulted on create, Filter, idLookup, Sort | Autonumber, Defaulted on create, Filter, idLookup, Nillable, Sort |
| `ProductUsageGrantId` | relationshipType | (none) | Lookup |
| `QuoteLineItemId` | relationshipType | Master-Detail | Lookup |
| `TokenResourceId` | relationshipType | (none) | Lookup |
| `UsageGrantRefreshPolicyId` | relationshipType | (none) | Lookup |
| `UsageGrantRolloverPolicyId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### Quote
Domain: Transaction Management (Core Object) | ERD fields: 90 | Org fields: 85

**ERD fields not found in org (5):**

- `Account`
- `EndDate`
- `TotalAdjustmentAmount`
- `TotalPriceWithTax`
- `TotalTaxAmount`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `PartnerAccountId` | relationshipType | (none) | Lookup |

### QuoteAction
Domain: Transaction Management | ERD fields: 8 | Org fields: 7

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### QuoteLineGroup
Domain: Transaction Management | ERD fields: 23 | Org fields: 23

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ParentQuoteLineGroupId` | relationshipType | (none) | Lookup |
| `QuoteId` | relationshipType | Master-Detail | Lookup |

### QuoteLineItem
Domain: Transaction Management (Core Object) | ERD fields: 90 | Org fields: 86

**ERD fields not found in org (4):**

- `TaxTreatmentId`
- `TotalAdjustmentDistAmount`
- `TotalPriceWithTax`
- `TotalTaxAmount`

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `QuoteId` | relationshipType | Master-Detail | Lookup |

### QuoteLineItemAttribute
Domain: Transaction Management | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeDefinitionId` | relationshipType | (none) | Lookup |
| `AttributePicklistValueId` | relationshipType | (none) | Lookup |

### QuoteLineRateCardEntry
Domain: Transaction Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `QuoteLineItemId` | relationshipType | Master-Detail | Lookup |
| `RateCardEntryId` | relationshipType | (none) | Lookup |
| `RateCardId` | relationshipType | (none) | Lookup |
| `RateUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### RateAdjustmentByAttribute
Domain: Rate Management | ERD fields: 18 | Org fields: 18

**ERD fields whose metadata disagrees with the org (7):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AttributeBasedAdjRuleId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |
| `RateCardEntryId` | relationshipType | (none) | Lookup |
| `RateCardId` | relationshipType | (none) | Lookup |
| `RateUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### RateAdjustmentByTier
Domain: Rate Management | ERD fields: 17 | Org fields: 17

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | double | datetime |
| `ProductId` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |
| `RateCardEntryId` | relationshipType | Master-Detail | Lookup |
| `RateCardId` | relationshipType | (none) | Lookup |
| `RateUnitOfMeasureId` | relationshipType | (none) | Lookup |

### RateCard
Domain: Rate Management | ERD fields: 8 | Org fields: 7

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### RateCardEntry
Domain: Rate Management | ERD fields: 19 | Org fields: 19

**ERD fields whose metadata disagrees with the org (9):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DefaultUnitOfMeasureClassId` | relationshipType | (none) | Lookup |
| `DefaultUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |
| `ProductSellingModelId` | relationshipType | (none) | Lookup |
| `RateCardId` | relationshipType | (none) | Lookup |
| `RateUnitOfMeasureClassId` | relationshipType | (none) | Lookup |
| `RateUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `UsageProductId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### RatingFrequencyPolicy
Domain: Rate Management | ERD fields: 7 | Org fields: 6

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### RatingRequest
Domain: Rate Management | ERD fields: 9 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |

### RatingRequestBatchJob
Domain: Rate Management | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BatchJobId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |
| `RatingRequestId` | relationshipType | (none) | Lookup |

### Refund
Domain: Billing (Core Object) | ERD fields: 51 | Org fields: 50

**ERD fields not found in org (1):**

- `LegalEntityAccountingPeriod`

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |

### RefundLinePayment
Domain: Billing (Core Object) | ERD fields: 20 | Org fields: 19

**ERD fields not found in org (1):**

- `LegalEntityAccountingPeriod`

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LegalEntityAccountingPeriodId` | relationshipType | (none) | Lookup |
| `LegalEntityId` | relationshipType | (none) | Lookup |

### RevenueTransactionErrorLog
Domain: Billing | ERD fields: 15 | Org fields: 15

**ERD fields whose metadata disagrees with the org (5):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AsyncOperationTrackerId` | relationshipType | (none) | Lookup |
| `PrimaryRecord2Id` | refersTo | Account, CreditMemoInvApplication, CreditMemoLine, CreditMemoLineInvoiceLine, CreditMemoLineTax, DebitMemo, DebitMemoLine, InvoiceLine, InvoiceLineTax, LegalEntyAccountingPeriod, Order, PaymentLineInvoice, PaymentLineInvoiceLine, RefundLinePayment, WebCart | Account, BillingSchedule, CreditMemoInvApplication, CreditMemoLine, CreditMemoLineInvoiceLine, CreditMemoLineRefund, CreditMemoLineTax, CreditMemoRefund, DebitMemo, DebitMemoLine, InvoiceLine, InvoiceLineTax, LegalEntyAccountingPeriod, Order, PaymentLineInvoice, PaymentLineInvoiceLine, RefundLinePayment, WebCart |
| `PrimaryRecord2Id` | relationshipType | (none) | Lookup |
| `PrimaryRecordId` | relationshipType | (none) | Lookup |
| `RelatedRecord2Id` | relationshipType | (none) | Lookup |
| `RelatedRecordId` | relationshipType | (none) | Lookup |

### SalesTransactionFulfillReq
Domain: Dynamic Revenue Orchestrator | ERD fields: 13 | Org fields: 12

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |
| `PlanId` | relationshipType | (none) | Lookup |
| `PreviousRequestId` | relationshipType | (none) | Lookup |

### SalesTransactionType
Domain: Transaction Management | ERD fields: 4 | Org fields: 3

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### SeqPolicySelectionCondition
Domain: Billing | ERD fields: 10 | Org fields: 9

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | picklist | datetime |
| `SequencePolicyId` | relationshipType | (none) | Lookup |

### SequenceGapReconciliation
Domain: Billing | ERD fields: 7 | Org fields: 6

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `OwnerId` | relationshipType | (none) | Lookup |
| `SequencePolicyId` | relationshipType | Master-Detail | Lookup |

### SequencePolicy
Domain: Billing | ERD fields: 20 | Org fields: 19

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | long | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### TaxEngine
Domain: Billing | ERD fields: 23 | Org fields: 22

**ERD fields not found in org (1):**

- `ShouldCaptureTaxesAtHeader`

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `MerchantCredentialId` | relationshipType | (none) | Lookup |
| `TaxEngineProviderId` | relationshipType | (none) | Lookup |

### TaxEngineInteractionLog
Domain: Billing | ERD fields: 21 | Org fields: 21

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `TaxEngineId` | relationshipType | (none) | Lookup |

### TaxEngineProvider
Domain: Billing | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `ApexAdapterId` | relationshipType | (none) | Lookup |

### TaxPolicy
Domain: Billing | ERD fields: 9 | Org fields: 7

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DefaultTaxTreatmentId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |

### TaxRate
Domain: Billing (Core Object) | ERD fields: 22 | Org fields: 19

**ERD fields not found in org (1):**

- `LegalEntity`

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `OwnerId` | relationshipType | (none) | Lookup |

### TaxTreatment
Domain: Billing | ERD fields: 13 | Org fields: 13

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LegalEntityId` | relationshipType | (none) | Lookup |
| `ProductId` | relationshipType | (none) | Lookup |

### TransactionJournal
Domain: Usage Management (Core Object) | ERD fields: 29 | Org fields: 27

**ERD fields not found in org (2):**

- `UsageResource`
- `UsageSummary`

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CreditGeneralLedgerAccountId` | relationshipType | (none) | Lookup |
| `DebitGeneralLedgerAccountId` | relationshipType | (none) | Lookup |
| `GeneralLedgerAcctAsgntRuleId` | relationshipType | (none) | Lookup |
| `ReferenceTransactionRecordId` | refersTo | CreditMemo, CreditMemoInvApplication, CreditMemoLine, CreditMemoLineInvoiceLine, CreditMemoLineTax, DebitMemoLine, DebitMemoLineTax, Invoice, InvoiceLine, InvoiceLineTax, Payment, PaymentLineInvoice, PaymentLineInvoiceLine, Refund, RefundLinePayment | CreditMemo, CreditMemoInvApplication, CreditMemoLine, CreditMemoLineInvoiceLine, CreditMemoLineRefund, CreditMemoLineTax, CreditMemoRefund, DebitMemoLine, DebitMemoLineTax, Invoice, InvoiceLine, InvoiceLineTax, Payment, PaymentLineInvoice, PaymentLineInvoiceLine, Refund, RefundLinePayment |
| `UsageResourceId` | relationshipType | (none) | Lookup |
| `UsageSummaryId` | relationshipType | (none) | Lookup |

### TransactionUsageEntitlement
Domain: Usage Management | ERD fields: 28 | Org fields: 28

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |
| `AssetId` | relationshipType | (none) | Lookup |

### UnitOfMeasure
Domain: Usage Management | ERD fields: 14 | Org fields: 12

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### UnitOfMeasureClass
Domain: Usage Management | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BaseUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `DefaultUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |

### UsageBillingPeriodItem
Domain: Usage Management | ERD fields: 19 | Org fields: 19

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |

### UsageCmtAssetRelatedObj
Domain: Usage Management | ERD fields: 7 | Org fields: 7

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AssetId` | relationshipType | (none) | Lookup |

### UsageCommitmentPolicy
Domain: Usage Management | ERD fields: 4 | Org fields: 4

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### UsageEntitlementAccount
Domain: Usage Management | ERD fields: 15 | Org fields: 14

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |
| `GrantBindingTargetId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### UsageEntitlementBucket
Domain: Usage Management | ERD fields: 17 | Org fields: 16

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `BucketBalanceUomId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

### UsageEntitlementEntry
Domain: Usage Management | ERD fields: 17 | Org fields: 17

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `EntitlementBucketId` | relationshipType | Master-Detail | Lookup |
| `LastViewedDate` | type | string | datetime |
| `ParentEntitlementBucketId` | relationshipType | (none) | Lookup |
| `TransactionUsageEntitlementId` | relationshipType | (none) | Lookup |
| `TransactionalBucketId` | relationshipType | (none) | Lookup |
| `UomId` | relationshipType | (none) | Lookup |

### UsageGrantRenewalPolicy
Domain: Usage Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### UsageGrantRolloverPolicy
Domain: Usage Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | int | datetime |

### UsageOveragePolicy
Domain: Usage Management | ERD fields: 4 | Org fields: 4

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |

### UsagePrdGrantBindingPolicy
Domain: Usage Management | ERD fields: 6 | Org fields: 6

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `Product2Id` | relationshipType | (none) | Lookup |

### UsageRatableSumCmtAssetRt
Domain: Usage Management | ERD fields: 9 | Org fields: 9

**ERD fields whose metadata disagrees with the org (1):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `CommitmentAssetId` | relationshipType | (none) | Lookup |

### UsageRatableSummary
Domain: Usage Management | ERD fields: 25 | Org fields: 25

**ERD fields whose metadata disagrees with the org (3):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |
| `AssetId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |

### UsageResource
Domain: Usage Management | ERD fields: 12 | Org fields: 11

**ERD fields whose metadata disagrees with the org (6):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `DefaultUnitOfMeasureId` | relationshipType | (none) | Lookup |
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |
| `TokenResourceId` | relationshipType | (none) | Lookup |
| `UnitOfMeasureClassId` | relationshipType | (none) | Lookup |
| `UsageDefinitionProductId` | relationshipType | (none) | Lookup |

### UsageResourcePolicy
Domain: Usage Management | ERD fields: 8 | Org fields: 8

**ERD fields whose metadata disagrees with the org (4):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `RatingFrequencyPolicyId` | relationshipType | (none) | Lookup |
| `UsageAggregationPolicyId` | relationshipType | (none) | Lookup |
| `UsageCommitmentPolicyId` | relationshipType | (none) | Lookup |
| `UsageOveragePolicyId` | relationshipType | (none) | Lookup |

### UsageSummary
Domain: Usage Management | ERD fields: 19 | Org fields: 19

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `AccountId` | relationshipType | (none) | Lookup |
| `UsageResourceId` | relationshipType | (none) | Lookup |

### ValTfrm
Domain: Dynamic Revenue Orchestrator | ERD fields: 14 | Org fields: 14

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `InputPicklistValueId` | relationshipType | (none) | Lookup |
| `OutputPicklistValueId` | relationshipType | (none) | Lookup |

### ValTfrmGrp
Domain: Dynamic Revenue Orchestrator | ERD fields: 9 | Org fields: 8

**ERD fields whose metadata disagrees with the org (2):**

| Field | Attribute | ERD value | Org value |
|-------|-----------|-----------|-----------|
| `LastViewedDate` | type | string | datetime |
| `OwnerId` | relationshipType | (none) | Lookup |

## Complete Objects (63)

These objects have no gaps between ERD and org:

- `ApprovalAlertContentDef` (5 fields)
- `AssessmentQuestion` (14 fields)
- `AssessmentQuestionAssignment` (5 fields)
- `AssessmentQuestionConfig` (4 fields)
- `AssessmentQuestionSet` (6 fields)
- `AssessmentQuestionSetConfig` (4 fields)
- `AssessmentQuestionVersion` (18 fields)
- `AttributeCategoryAttribute` (5 fields)
- `AttributePicklistValue` (12 fields)
- `BindingObjUsageRsrcPlcy` (12 fields)
- `ChannelProgram` (6 fields)
- `ChannelProgramLevel` (7 fields)
- `ChannelProgramMember` (6 fields)
- `ClauseCatgConfiguration` (6 fields)
- `CollectionPlan` (28 fields)
- `CollectionPlanItem` (8 fields)
- `Contact` (57 fields)
- `Contract` (51 fields)
- `CurrencyType` (5 fields)
- `CustomPermission` (8 fields)
- `DocumentClauseSet` (7 fields)
- `EmailTemplate` (22 fields)
- `ExpressionSet` (13 fields)
- `FlowOrchestration` (25 fields)
- `FulfillmentOrder` (57 fields)
- `IndexRate` (9 fields)
- `IntegrationProviderDef` (22 fields)
- `NamedCredential` (17 fields)
- `ObjectStateActionDefinition` (9 fields)
- `ObjectStateDefinition` (11 fields)
- `ObjectStateTransition` (8 fields)
- `ObjectStateTransitionAction` (8 fields)
- `ObjectStateValue` (8 fields)
- `OmniProcess` (35 fields)
- `OmniProcessAsmtQuestionVer` (7 fields)
- `OmniProcessElement` (18 fields)
- `OmniScriptConfig` (3 fields)
- `OrderItemDetail` (14 fields)
- `OrderItemRecipient` (20 fields)
- `PaymentRetryRuleSet` (11 fields)
- `PaymentScheduleTreatmentDtl` (12 fields)
- `PriceBookRateCard` (6 fields)
- `PricingApiExecution` (8 fields)
- `ProcedurePlanCriterion` (7 fields)
- `ProdtAttrScope` (5 fields)
- `Product2` (34 fields)
- `ProductCatalog` (9 fields)
- `ProductCategory` (11 fields)
- `ProductClassification` (6 fields)
- `ProductClassificationAttr` (26 fields)
- `ProductComponentGroup` (10 fields)
- `ProductComponentGrpOverride` (8 fields)
- `ProductConfigFlowAssignment` (7 fields)
- `ProductRampSegment` (8 fields)
- `ProductRelComponentOverride` (15 fields)
- `ProductRelationshipType` (7 fields)
- `ProductUsageResource` (10 fields)
- `QuoteLineDetail` (14 fields)
- `QuoteLineItemRecipient` (20 fields)
- `QuoteLineRateAdjustment` (6 fields)
- `SalesTrxnDeleteEvent` (3 fields)
- `TransactionProcessingType` (10 fields)
- `UsageResourceBillingPolicy` (7 fields)
