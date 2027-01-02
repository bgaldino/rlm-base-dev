# Revenue Cloud Permissions Reference

This document describes the Permission Set Licenses (PSLs), Permission Set Groups (PSGs), and individual Permission Sets used by the RLM Base Foundations project, how they map to feature flags, and the order in which they are assigned during `prepare_rlm_org`.

---

The platform's licenses, permission sets and groups below are named in the `sets` of
[`config/access_catalog.yml`](../../config/access_catalog.yml), one set per assignment step, and assigned by
`assign_org_access` by what the org has: a name the catalog lists as `when_available` is skipped on an org that
lacks it, and any other missing name fails the step. Three exceptions name platform sets in their own steps: the sales rep's
guided selling access, `OmniStudioAdmin` and `ProductCatalogManagementAdministrator`
(`prepare_guidedselling` step 1), and `force__HeadlessToolkitManage` (`prepare_mcp` step 6). The permission sets this repository deploys are still the
`api_names` of their own steps in `cumulusci.yml`. To check a built org against both, and to see what an org
offers that neither names, run `report_org_access`: see [Org Access Report](org-access-report.md).

## Permission Set Licenses (PSLs)

PSLs are Salesforce-managed licenses that must be assigned to a user before the corresponding permission sets or PSGs can take effect. They are assigned early in `prepare_core` — step 4, then `assign_feature_psls` (steps 1, 2, 3, 4), i.e. build steps 1.4 and 1.8.1–1.8.4 — before any PSGs or permission sets. Two exceptions, each for another user than the running one: the sample billing portal user's `BillingAdvancedExpCloudUserPsl` is assigned inside `prepare_billing` > `prepare_billing_portal` (build step 13.23.7), just before its permission set, and the sales rep's `OmniStudioDesigner` in `prepare_personas` (build step 29.19), together with its permission sets.

### Core RLM PSLs (set `core_licenses`) -- Always Assigned

Assigned unconditionally at `prepare_core` step 4 → `assign_org_access` — build step 1.4 (25 licenses).

| PSL API Name | Capability Area |
|---|---|
| `BREDesigner` | Business Rules Engine design |
| `BRERuntime` | Business Rules Engine execution |
| `CorePricingDesignTime` | Pricing configuration |
| `DataProcessingEnginePsl` | Data processing engine |
| `DecimalQuantityDesigntimePsl` | Decimal quantity design |
| `DecimalQuantityRuntimePsl` | Decimal quantity runtime |
| `DocGenDesignerPsl` | Document generation design |
| `DocumentBuilderUserPsl` | Document builder |
| `DynamicRevenueOrchestratorUserPsl` | Dynamic Revenue Orchestration |
| `IndustriesConfiguratorPsl` | Product configurator |
| `Microsoft365WordPsl` | Word template integration |
| `OmniStudioDesigner` | OmniStudio flow design |
| `ProductCatalogManagementAdministratorPsl` | Product catalog admin |
| `ProductDiscoveryUserPsl` | Product discovery |
| `RatingDesignTimePsl` | Rating/usage design |
| `RatingRunTimePsl` | Rating/usage runtime |
| `RevenueLifecycleManagementUserPsl` | Core RLM user access |
| `RevLifecycleMgmtBillingPsl` | RLM billing |
| `UsageDesignTimePsl` | Usage design |
| `UsageRunTimePsl` | Usage runtime |
| `WalletManagementUserPsl` | Wallet management |
| `BillingAdvancedPsl` | Advanced billing |
| `IndustriesARCPsl` | Asset Recovery |
| `CollectionsAndRecoveryPsl` | Collections |
| `RevPromotionsManagementPsl` | Promotions management |

### `EinsteinAnalyticsPlusPsl` (set `analytics_licenses`) -- Always Assigned

Assigned at `assign_feature_psls` step 3 → `assign_org_access` — build step 1.8.3 — on every build.
`RLM_RCB` and `RLM_RMI` need it: on the standard scratch orgs measured, the platform adds the
`UseTemplatedApp` permission to both groups, no member set's own license allows it, and without
this license the org refuses both assignments, and the core group step (`prepare_core` step 10) fails
there with the org's reason. The `analytics` flag does not turn this license
off; it gates turning on Data Pipelines and CRM Analytics.

### CLM PSLs (set `clm_licenses`) -- `clm: true`

Assigned at `assign_feature_psls` step 1 → `assign_org_access` — build step 1.8.1 (11 licenses). Several overlap with core PSLs; Salesforce deduplicates automatically.

| PSL API Name | Capability Area |
|---|---|
| `AIAcceleratorPsl` | AI Accelerator (requires RevenueIntelligence feature) |
| `ClauseManagementUser` | Clause management |
| `CLMAnalyticsPsl` | CLM analytics |
| `ContractManagementUser` | Contract management |
| `ContractsAIUserPsl` | Contracts AI |
| `DocGenDesignerPsl` | Document generation (also in the core PSL list) |
| `DocumentBuilderUserPsl` | Document builder (also in the core PSL list) |
| `InsightsCGAnalyticsPsl` | Insights analytics |
| `Microsoft365WordPsl` | Word integration (also in the core PSL list) |
| `ObligationManagementUser` | Obligation tracking |
| `OmniStudioDesigner` | OmniStudio (also in the core PSL list) |

### Einstein / AI PSLs (set `einstein_licenses`) -- `einstein: true`

Assigned at `assign_feature_psls` step 2 → `assign_org_access` — build step 1.8.2 (4 licenses).

| PSL API Name | Capability Area |
|---|---|
| `AgentforceServiceAgentBuilderPsl` | Agentforce builder |
| `EinsteinGPTCopilotPsl` | Einstein Copilot |
| `EinsteinGPTPromptTemplatesPsl` | Prompt templates |
| `EinsteinGPTAiSkillsManagerPsl` | Managing AI skills in the org (assigned when the org has it) |

### Template org PSLs (set `tso_licenses`) -- every build, when available

Assigned in `assign_feature_psls` step 4 on every build, each license when the org has it (23 licenses). A Trialforce template org has them; the standard scratch shapes measured have none. These are licenses for Sales Cloud Unlimited, Einstein features, and engagement tools.

| PSL API Name | Capability Area |
|---|---|
| `AutomatedActionsPsl` | Automated actions |
| `EinsteinAgentCWUPsl` | Einstein Agent |
| `EinsteinAgentPsl` | Einstein Agent |
| `EinsteinCopilotReviewMyDayPsl` | Review My Day |
| `EinsteinDiscoveryInTableauPsl` | Discovery in Tableau |
| `EinsteinGPTCallExplorerPsl` | Call explorer |
| `EinsteinGPTCreateClosePlanPsl` | Close plan creation |
| `EinsteinGPTGetProductPricingPsl` | Product pricing copilot |
| `EinsteinGPTGroundingStructuredDataPsl` | Structured data grounding |
| `EinsteinGPTMeetingFollowUpPsl` | Meeting follow-up |
| `EinsteinGPTSalesCallSummariesPsl` | Sales call summaries |
| `EinsteinGPTSalesEmailsPsl` | Sales emails |
| `EinsteinGPTSalesMiningPsl` | Sales mining |
| `EinsteinGPTSalesSummariesPsl` | Sales summaries |
| `EinsteinGPTSendMeetingRequestPsl` | Meeting requests |
| `EinsteinSalesGenerativeInsightsPsl` | Generative insights |
| `EinsteinSalesRepFeedbackPsl` | Rep feedback |
| `ERIPlatformBasic` | ERI platform |
| `SalesActionFindPastCollaboratorsPsl` | Find collaborators |
| `SalesActionReviewBuyingCommitteePsl` | Buying committee review |
| `SalesCloudUnlimitedAnalyticsAdminPsl` | SCU analytics admin |
| `SalesCloudUnlimitedPsl` | Sales Cloud Unlimited |
| `SalesEngagementBasicPsl` | Sales engagement |

---

## Permission Set Groups (PSGs)

PSGs bundle multiple Salesforce-managed permission sets into capability-area groups. A few PSGs also include a repo-owned permission set from the same folder, which fills a field-access gap in the standard ones (see `RLM_RCB` below). The PSG metadata is deployed at `prepare_core` step 7 → `deploy_pre` (build step 1.7) from `unpackaged/pre/3_permissionsetgroups/`, recalculated at step 9, then assigned to the running user at step 10 (build steps 1.9 and 1.10; step 1.12 then assigns the template org permission sets directly on every build, each when the org has it). `RLM_RCB` is force-recalculated once more at `prepare_billing` step 20 (`recalculate_billing_psg_after_settings`, build step 13.20), after the billing settings add the Dispute fields its managed Billing Admin set grants; see the troubleshooting skill → *PSG reads "Updated" but its users lack fields*.

### Core PSGs (set `core_groups`) -- Always Assigned

These 11 PSGs are assigned unconditionally. Together they provide admin-level access to all core RLM capabilities.

#### RLM_PSL -- Core Admin Permission Sets (17 permission sets)

The primary lifecycle PSG. Bundles the essential RLM API permission sets for quoting, ordering, contracting, amendments, renewals, and cancellations.

| Permission Set | Purpose |
|---|---|
| `CorePricingAdmin` | Pricing administration |
| `DocumentBuilderUser` | Document builder |
| `PlaceSupplementalOrders` | Supplemental order placement |
| `RevLifecycleManagementCalculatePricesApi` | Calculate Prices API |
| `RevLifecycleManagementCalculateTaxesApi` | Calculate Taxes API |
| `RevLifecycleManagementCoreCPQAssetization` | Core CPQ assetization |
| `RevLifecycleManagementCreateContractApi` | Create Contract API |
| `RevLifecycleManagementCreateOrderFromQuote` | Quote-to-Order conversion |
| `RevLifecycleManagementInitiateAmendmentApi` | Amendment initiation API |
| `RevLifecycleManagementInitiateCancellationApi` | Cancellation initiation API |
| `RevLifecycleManagementInitiateRenewalApi` | Renewal initiation API |
| `RevLifecycleManagementPlaceOrderApi` | Place Order API |
| `RevLifecycleManagementProductAndPriceConfigurationApi` | Product/Price config API |
| `RevLifecycleManagementProductImportApi` | Product Import API |
| `RevLifecycleManagementQuotePricesTaxes` | Quote pricing and taxes |
| `RevLifecycleManagementTaxConfiguration` | Tax configuration |
| `RevLifecycleManagementUsageDesignUser` | Usage design |

#### RLM_RCB -- Revenue Cloud Billing Advanced (19 permission sets)

Billing super-user PSG covering invoicing, payments, credit memos, tax, collections, and accounting. Seventeen are Salesforce-managed. The other two, `RLM_BillingAccountFieldAccess` and `RLM_DeleteInvoices`, are repo-owned and deploy from the same folder.

| Permission Set | Purpose |
|---|---|
| `AnalyticsStoreUser` | Analytics data access |
| `BillingAdvancedPaymentAdministrator` | Payment admin |
| `BillingAdvancedPaymentOperations` | Payment operations |
| `BillingCollectionsAndRecoverySpecialist` | Collections |
| `CollectionsAndRecoveryAdmin` | Collections and recovery admin |
| `DataProcessingEngineUser` | DPE access |
| `DocGenDesigner` | Doc generation |
| `RevenueLifecycleManagementAccountingAdmin` | Accounting admin |
| `RevenueLifecycleManagementBillingAdmin` | Billing admin |
| `RevenueLifecycleManagementBillingCreateInvoiceFromBillingScheduleApi` | Invoice creation API |
| `RevenueLifecycleManagementBillingCreditMemoOperations` | Credit memo ops |
| `RevenueLifecycleManagementBillingCustomerService` | Customer service |
| `RevenueLifecycleManagementBillingInvoiceErrorRecoveryApi` | Invoice error recovery |
| `RevenueLifecycleManagementBillingOperations` | Billing operations |
| `RevenueLifecycleManagementBillingTaxAdmin` | Billing tax admin |
| `RevenueLifecycleManagementBillingVoidPostedInvoiceApi` | Void invoice API |
| `RevenueLifecycleManagementCreateBillingScheduleFromBillingTransactionApi` | Billing schedule API |
| `RLM_BillingAccountFieldAccess` (repo-owned) | Read/edit FLS on `BillingAccount` Shipping Address, Bill Day of Month, Payment Term and Bill To Contact. The standard Billing permission sets omit the first three and make Bill To Contact read-only, so fresh 264 orgs hide them from the Billing Account form even though the standard layout includes them |
| `RLM_DeleteInvoices` (repo-owned) | Enables the **Delete Invoice and Invoice Lines** user permission (`BillingInvoiceSuperUser`), which the managed Billing Admin set leaves off. Without it, only Draft and Canceled invoices can be deleted. Not in the Billing Admin, Billing Operations or Credit Memo Operations persona groups, so only `RLM_RCB` holders get it. The Account Reset's Delete Billing checks for it before deleting posted invoices, and keeps them for a user without it |

#### RLM_NGP -- Salesforce Pricing (4 permission sets)

| Permission Set | Purpose |
|---|---|
| `CorePricingAdmin` | Pricing admin |
| `CorePricingDesignTimeUser` | Pricing design |
| `CorePricingManager` | Pricing management |
| `DecimalQuantityDesigntime` | Decimal quantity |

Which Help persona each pricing set serves, plus record sharing for runtime users:
[`org-enablement-and-permissions.md`](../../skills/pricing-setup/references/org-enablement-and-permissions.md).

#### RLM_CFG -- Revenue Cloud Configurator (3 permission sets)

| Permission Set | Purpose |
|---|---|
| `AdvancedConfiguratorDesigner` | Advanced configurator |
| `IndustriesConfiguratorPlatformApi` | Configurator platform API |
| `ProductConfigurationRulesDesigner` | Configuration rules |

#### RLM_PCM -- Product Catalog Management (3 permission sets)

| Permission Set | Purpose |
|---|---|
| `ProductCatalogManagementAdministrator` | PCM admin |
| `ProductCatalogManagementViewer` | PCM viewer |
| `ProductDetailsApiCache` | Product details API cache |

#### RLM_CLM -- Salesforce Contracts (5 permission sets)

| Permission Set | Purpose |
|---|---|
| `CLMAdminUser` | CLM admin |
| `ClauseDesigner` | Clause design |
| `DocGenDesigner` | Doc generation |
| `Microsoft365WordDesigner` | Word template design |
| `ObligationManager` | Obligation management |

#### RLM_DOC -- Document Generation and Builder (2 permission sets)

| Permission Set | Purpose |
|---|---|
| `DocGenDesigner` | Doc generation design |
| `DocumentBuilderUser` | Document builder |

#### RLM_DRO -- Dynamic Revenue Orchestrator (4 permission sets)

| Permission Set | Purpose |
|---|---|
| `DFODesignerUser` | DFO designer |
| `DFOManagerOperatorUser` | DFO manager/operator |
| `DfoAdminUser` | DFO admin |
| `OrderSubmitUser` | Order submission |

#### RLM_USG -- Usage and Rating Management (9 permission sets)

| Permission Set | Purpose |
|---|---|
| `DecimalQuantityDesigntime` | Decimal quantity |
| `RatingAdmin` | Rating admin |
| `RatingDesignTimeUser` | Rating design |
| `RatingManager` | Rating management |
| `RatingRunTimeUser` | Rating runtime |
| `RevLifecycleManagementUsageDesignUser` | Usage design |
| `UsageManagementDesigner` | Usage management design |
| `UsageManagementRunTimeUser` | Usage management runtime |
| `WalletManagementUser` | Wallet management |

#### RLM_RMI -- Revenue Management Intelligence (2 permission sets)

| Permission Set | Purpose |
|---|---|
| `AnalyticsStoreUser` | Analytics data access |
| `PulseRuntimeUser` | Pulse runtime |

#### RLM_QB_AI -- QuantumBit AI (empty)

Placeholder PSG with no permission sets. AI permission sets are assigned separately via the `einstein_permission_sets` set when `einstein: true`.

### Template org permission sets (set `tso_member_permission_sets`) -- every build, when available

Assigned to the build user in `prepare_core` step 12 via `assign_org_access` on every build, each one when the org has it. These 50 platform permission sets span Sales Cloud Unlimited, Einstein AI, Tableau, CLM AI, Data Cloud, and engagement features. A Trialforce template org has them; a standard scratch shape has a few. They were the members of an `RLM_TSO` permission set group, which the repository no longer deploys; an org built earlier keeps that group until it is removed by hand.

<details>
<summary>Full list (50 permission sets)</summary>

`AIAcceleratorPsl`, `AdvancedCsvDataImport`, `AnalyticsQueryService`, `CDPAdmin`, `CGAnalyticsAdmin`, `CLMAnalyticsAdmin`, `CallCoachingIncluded`, `CallCoachingUserPsl`, `ContractsAIClauseDesigner`, `ContractsAIRuntimeUser`, `DataCloudMtrcsVisualizationPsl`, `EinsteinActivityCaptureIncluded`, `EinsteinAgentCWU`, `EinsteinAnalyticsAdmin`, `EinsteinAnalyticsPlusAdmin`, `EinsteinAssistantPsl`, `EinsteinCopilotReviewMyDay`, `EinsteinDiscoveryInTableau`, `EinsteinGPTCallExplorerPsl`, `EinsteinGPTGetProductPricing`, `EinsteinGPTSalesCallSummaries`, `EinsteinGPTSalesEmails`, `EinsteinGPTSalesMiningPsl`, `EinsteinGPTSalesSummaries`, `EinsteinGPTSearchAnswers`, `EinsteinPredictionsManagerAdmin`, `EinsteinReplyRecommendations`, `EinsteinSearchAnswers`, `EinsteinSendMeetingRequestCopilot`, `EinsteinServiceInnovations`, `GenieAdmin`, `HighVelocitySalesCadenceCreatorIncluded`, `HighVelocitySalesQuickCadenceCreatorIncluded`, `HighVelocitySalesUserIncluded`, `InboxIncluded`, `MetadataStudioUser`, `NLPServicePsl`, `PipelineInspectionIncluded`, `PrismBackofficeUser`, `PrismPlaygroundUser`, `QueryForDataPipelines`, `SalesActionReviewBuyingCommittee`, `SalesCloudEinsteinIncluded`, `SalesCloudUnlimitedIncluded`, `SalesMeetingsIncluded`, `TableauEinsteinAdmin`, `TableauEinsteinAnalyst`, `TableauEinsteinIncludedAppBusinessUser`, `TableauIncludedAppManager`, `TableauUser`
</details>

### Copilot/Catalog PSGs (sets `tso_platform_groups` / `agents_groups` / `unified_catalog_groups`)

These Salesforce-managed PSGs are assigned in these contexts:

| PSG | Assigned When | Flow Step |
|---|---|---|
| `CopilotSalesforceUserPSG` | `tso: true` OR `agents: true` | `prepare_tso` step 1 / `prepare_agents` step 1 |
| `CopilotSalesforceAdminPSG` | `tso: true` OR `agents: true` | `prepare_tso` step 1 / `prepare_agents` step 1 |
| `UnifiedCatalogAdminPsl` | every build, when the org has it and its license has a free seat (set `unified_catalog_groups`) | `assign_feature_permission_sets` step 3 |
| `UnifiedCatalogDesignerPsl` | every build, when the org has it (set `unified_catalog_groups`) | `assign_feature_permission_sets` step 3 |

### Manufacturing PSG (set `mfg_core_groups`) -- `mfg_core: true`

`RLM_MFG_scratch` deploys with `unpackaged/post_manufacturing_core`, not with the core groups, because most of its members exist only on an org with the Manufacturing licenses (scratch shape `ent-mfg`). It holds the repo-owned set `RLM_MFG_RCA` and 16 platform sets: Copilot (admin and user), decimal quantity (design and run time), account forecast, advanced account forecast, account manager targets, sales agreements and their pricing, catalog and bulk update sets, rebate management and ship-and-debit management (admin and user), and `OmniStudioExecution`. `RLM_MFG_RCA` gives access to four Apex classes, the manufacturing fields, service contracts, their line items and entitlements, and the configurator status field on quote and order lines, which ships with `constraints`. It also shows the Sales Agreements tab, reads accounts and contacts, and grants the standard fields the flows use: edit on the sales agreement of contracts and orders, the order's addresses, and price and the actuals calculation mark on sales agreement products; edit on the contract term, which no manufacturing flow sets and users enter; edit on the contract's source quote, which the platform's contract action fills only for a user who has it; read on price and planned quantity on the sales agreement product schedules.

`prepare_manufacturing` recalculates the group and assigns it to the build user, and to nobody else: the scratch shape has one Rebate Management seat and two Sales Agreement seats [Measured: 2026-12-24, 264, ent-mfg scratch].

**A seller without the whole group.** Someone who makes sales agreements needs `RLM_MFG_RCA`, the platform set Manufacturing Sales Agreements (`ManufacturingSalesAgreementsPsl`) with its license, and the platform set Product Catalog Features for Sales Agreements (`ProductCatalogMgmtForSalesAgr`): without the last one, an agreement from a quote with the same product on two lines is refused [Measured: 2026-12-26, 264, ent-mfg scratch]. The pricing contract also needs the CreateContract API set (`RevLifecycleManagementCreateContractApi`) [Help: ind.qocal_create_contract_revenue_cloud], which the sales representative persona has. With these sets, a contract that this persona makes with a sales agreement has its source quote, and the flow that adds the sample obligations runs [Measured: 2026-12-27, 264, ent-mfg scratch]. With read only on that field in `RLM_MFG_RCA` the source quote stayed empty, without a message, and the flow did not run [Measured: 2026-12-26, 264, ent-mfg scratch].

> **Possibly not only a manufacturing gap.** Any user who makes contracts may need edit on `Contract.SourceQuoteId`. `RLM_MFG_RCA` is the only set in this repository that grants the field, and other user types are still to be tested. The build's own Create Contracts flow (`RLM_CreateContractFromQuote`) writes the field itself, in an update after the contract is made. Not measured: whether that update saves it for the sales representative persona without the grant. The flow that adds the sample obligations starts only when a contract is created with its source quote.

**The Rebates app and the forecast tab.** The app `RLM_MFG_Rebates` (`mfg_rebates`) is opened by the `Admin` profile that step 31 deploys, and by no permission set. Its tabs, and the Advanced Forecasts tab (`mfg_aaf`), are standard tabs; no set in this repository turns on those of the rebate and forecast objects. The System Administrator profile showed them all [Measured: 2026-12-26, 264, ent-mfg scratch]. Access to the rebate and forecast objects comes from the platform sets in `RLM_MFG_scratch`, so the build gives it to the build user only.

---

## Feature-Gated Permission Sets

Individual permission sets defined in project metadata (for example under `force-app/` and `unpackaged/post_*` directories) and assigned conditionally. These grant access to custom fields, Apex classes, or agent configurations specific to each feature.

### Explicitly Assigned Permission Sets

These are assigned via `assign_permission_sets` in their respective flows — to the
**running user** unless the step passes `user_alias`, in which case they land on that
persona user instead. See the persona rows in the flow inventory below.

> ⚠️ **`RLM_UtilitiesPermset` grants a destructive, system-mode entry point, and only
> admins can use it.** It grants `RLM_AccountUtilities`, which is declared `without sharing`,
> so the reset deletes an account's orders, assets, contracts, invoices, collection plans,
> disputes and their cases, quotes, opportunities and usage graph regardless of sharing. The
> Account Reset is for administrators only (owner decision, todo 397, 2026-11-26: "only let
> admins do account resets. It's just for demos, POCs and testing"): the class refuses a user
> without both Modify All Data and View All Data before it reads or changes anything ("Account
> reset is for administrators: it needs the Modify All Data and View All Data permissions.
> Nothing was changed."), and the Reset Account action on `RLM_Account_Record_Page` is hidden
> from such a user by a visibility rule on the same two permissions. The set is therefore
> assigned only to the running admin, not to the salesrep persona. Posted invoices are deleted
> only for an admin who also has **Delete Invoice and Invoice Lines** (`BillingInvoiceSuperUser`,
> from `RLM_DeleteInvoices`). The sharing mode is deliberate: the reset must remove records
> the running user cannot see, or the account is left half-reset, so do not switch the class
> to `with sharing`.

Not every assigned set has a row here; the assignment order below lists them all.

| Permission Set | Feature Flag(s) | Flow / Step | What It Grants |
|---|---|---|---|
| `RLM_QuantumBit` | *(none)* | `prepare_quantumbit` step 4, on every build | FLS on the fields `force-app` adds to Order, Quote and their lines, and on contract fields; on a tso build `deploy_post_tso` replaces it with a copy that adds field permissions and grants to the `BillingSystemExtCredentials` and `SalesforceContractsExtCredentials` principals |
| `RLM_CALM_SObject_Access` | `quantumbit` + `calmdelete` | `prepare_quantumbit` step 12 | SObject access for CALM Delete operations |
| `RLM_Approvals` | `approvals` | `prepare_approvals` step 3 (running user) · `prepare_personas` step 11 (salesrep user, when `personas` is on) | FLS on approval fields (read-only on both stored pricing outputs on quote lines and order products: the pricing engine writes them in system context, and user edit access would let a rep lower the level before submitting) + `RLM_AA_Submit_Approval` Apex class |
| `RLM_ApprovalStatusEdit` | `tso` + `approvals` | `prepare_approvals` step 5 (running user) | Edit on `Quote.RLM_Approval_Status__c`, which `RLM_Approvals` gives read-only. It deploys with `approvals` on any build and is assigned only on a tso build. Someone with this set can mark a quote approved without an approval |
| `RLM_DocGen` | `docgen` | `prepare_docgen` step 10 (running user) · `prepare_personas` step 17 (salesrep user, when `personas` is on) | Read on the seller, account name and sales rep name fields (Quote) and the product name (QuoteLineItem). The persona's own set does not name the Quote fields, because they ship only with `docgen` (the account name also with `approvals`) |
| `RLM_Constraints` | `constraints` | `prepare_constraints` step 3 | FLS on `RLM_ConstraintEngineNodeStatus__c` (3 objects) |
| `RLM_PRM` | `prm` + `prm_exp_bundle` + `tso` | `prepare_prm` step 7 | FLS on partner/channel program fields |
| `RLM_PRM_QuoteCreation` | `prm` + `prm_pricing` | `prepare_personas` step 18 (salesrep user, when `personas` is on) | What the **New Quote** button on an opportunity needs beyond the persona's own set, and nothing else: read on `Account.RLM_Primary_Reseller__c` and `Account.RLM_Primary_Distributor__c`, read and edit on `Quote.RLM_Distributor_Account__c`. With partner pricing on, the button fills the quote's partner and distributor with the user's own access, so without the three fields it fails on every account, one with no reseller included [Measured: 2026-12-26, 264, scratch]. Give this set to other people who make quotes; `RLM_PRM_Pricing`, which the running user gets, also lets its holder change an account's reseller and distributor and the partner prices on a quote line |
| `RLM_QuotingAgent` | `agents` | `prepare_agents` step 10 | Agent access to `RLM_Revenue_Quote_Management`; none while todo 538 excludes that agent from publish (a platform defect) |
| `RLM_QuotingAssistant` | `agents` | `prepare_agents` step 10 | Agent access to `RLM_Quoting_Assistant`; none while todo 538 excludes that agent from publish (a platform defect) |
| `RLM_BillingEmployeeAgent` | `agents` | `prepare_agents` step 10 | Agent access to `RLM_Billing_Employee_Assistance` |
| `RLM_ApprovalAgent` | `agents` | `prepare_agents` step 10 | Agent access to `RLM_Approval_Agent` |
| `RLM_AgentAccess` | `agents` | `prepare_agents` step 12 (running user) · `prepare_personas` step 16 (salesrep user, when `personas` is on) | The user permission `RevAgenticApiAccess` and nothing else: a user's agent can reach the Revenue Cloud agent tools. The user must hold the Revenue Cloud license (`RevenueLifecycleManagementUserPsl`) or the assignment is refused. No platform permission set grants it |
| `RLM_AgentAccessAdmin` | `agents` | `prepare_agents` step 12 (running user) — **not** assigned to the salesrep persona | The user permission `RevAgenticApiAdminAccess` and nothing else: the administrator side of the same access. Same license requirement |
| `RLM_UtilitiesPermset` | `utils` | `prepare_quantumbit` step 5 (running user) — **not** assigned to the salesrep persona | `RLM_AccountUtilities` Apex class access. **Destructive** — that invocable deletes account-related orders, assets, contracts, invoices (posted ones only for a user with `BillingInvoiceSuperUser`), credit memos, Draft and Canceled debit memos, collection plans and disputes with their cases, **plus the account's entire usage graph** (usage summaries, ratable summaries, entitlements, entitlement buckets, and rated transaction journals with their record alerts). Every reset deletes the assets with their rate card entries, usage resource policies and commitment links; a contract it deletes takes its own policies, rate card entries and commitment links. Its Scope is Full by default, which also deletes the quotes and opportunities; Transactional keeps the account's opportunities and quotes, except quotes built on its assets (renewals and amendments), renewal opportunities, and an opportunity whose quotes are all deleted. **Admins only**: the class refuses a user without both Modify All Data and View All Data before it reads anything, and the Reset Account action is hidden from them on `RLM_Account_Record_Page`. `deploy_post_utils` ships the whole surface under the same flag: class, `Account.RLM_Reset_Account` quick action and its flows. |
| `RLM_ExpressionSetManager` | `utils` | `prepare_quantumbit` step 5 | `RLM_ExpressionSetManagerController` Apex class access; object READ on `ExpressionSet` and READ+EDIT on `ExpressionSetVersion` (controller USER_MODE SOQL; no FLS — the selected fields are `permissionable=false`); `RLM_SessionId` Visualforce page access; **`ApiEnabled`** (broad — required for the `$Api.Session_ID` loopback to work against REST; a Named Credential is the scoped alternative). The controller also reads `ContextDefinition`, `ExpressionSetDefinition`, and the junction, but those are `IsCustomizable=false` platform entities — object perms on them are silently dropped and their read is platform/feature-governed (like `AsyncApexJob`). Grant set verified on a live scratch org (2026-07-22): deploys clean, file==org, all fields non-permissionable. |
| `RLM_DecisionTableManager` | `utils` | `prepare_quantumbit` step 5 (running user) · **`prepare_personas` step 9 (salesrep persona — non-admin)** | `RLM_DecisionTableManagerController` Apex class access, and nothing else. Deliberately narrow: the controller reads decision-table metadata and queues the platform's own refresh action — it deletes nothing, and Setup's Refresh button is a separate path with a different gate. **The Manager's Refresh still needs Modify All Data and Customize Application**: the controller checks both before it starts the refresh flow [Repo: `canRefreshTables`]. Without that check, Salesforce's own gate on the Refresh Decision Table action, which no permission set can narrow, would still refuse a user with neither permission: a `with sharing` class starting the bulk flow the same way queued nothing for that user [Measured: 2026-11-19, 264, scratch, one org]. Some other paths refreshed for a non-admin when measured, including the repo's contract- and order-activation flows, and the Connect refresh route has a different gate (decision-tables skill, `refresh-permissions.md`). So for the salesrep persona the Manager is a read-only freshness view, with Refresh disabled and the reason shown. Object permissions on `DecisionTable` and friends are NOT granted and are not needed; they are setup entities whose read is platform-governed. Assigned to the persona because the component sits on the shared Home page, so withholding it leaves a visible section that errors. |
| `RLM_RebuildSearchIndex` | `utils` | `prepare_quantumbit` step 5 (running user) — **not** assigned to the salesrep persona | `RLM_RebuildSearchIndex` Apex class access; `RLM_SessionId` Visualforce page access; **`ApiEnabled`** (broad — same `$Api.Session_ID` loopback dependency as `RLM_ExpressionSetManager`, same Named Credential escape hatch). **No object permissions**, because the class runs no SOQL and no DML — its whole surface is one Connect callout to `/connect/pcm/index/deploy`. That callout carries the running user's session, so the endpoint applies that user's own catalog permissions; this set deliberately does not re-grant them, and a user without them gets `isSuccess=false` plus the endpoint's status code surfaced in the component rather than a silent no-op. Withheld from the persona because `ApiEnabled` is a broad system permission and a full catalog index rebuild is an admin operation — the same call already made for `RLM_ExpressionSetManager`. Before this set existed the class was granted in **no** permission set anywhere in the repo. |
| `RLM_UsageUploader` | `utils` | `prepare_quantumbit` step 5 (running user) · **`prepare_personas` step 9 (salesrep persona — non-admin)** | `RLM_UsageUploaderController` Apex class access. Inserts `TransactionJournal` for usage upload, reads usage-related objects. Controller uses `Security.stripInaccessible(CREATABLE, ...)` for DML security hardening. All 15 SOQL queries reachable from `@AuraEnabled` methods use **`WITH USER_MODE`** — live-verified on 264: deploys clean, all Apex tests pass in-org. `uploadUsage` additionally validates quantity/date inputs and confirms the requested usage resource belongs to the asset's product before inserting. **Object permissions**: `TransactionJournal` CREATE+READ (`RLM_USG`, which the admin user holds and the sales rep persona doesn't, has READ but not CREATE); READ on `Asset`, `UsageResource`, `ProductUsageResource`, `UnitOfMeasure`, `UnitOfMeasureClass`, `AssetRateCardEntry`, `BindingObjectRateCardEntry` (the rates of an asset bound to an account, contract or custom object; without this object read such an asset shows no rates and an unbound asset is unaffected), `RateAdjustmentByTier`, `TransactionUsageEntitlement`, `UsageEntitlementBucket`, `ProductUsageResourcePolicy`, `UsageOveragePolicy`, `Account`, `Contact`, `Product2`, `RateCard`, `RateCardEntry` (`ProductUsageResourcePolicy` and `UsageOveragePolicy` back the `getGrantsForAsset` overage lookup — without them its `WITH USER_MODE` query throws and the catch blanks `chargeForOverage`, shown as `N/A`; parent-lookup / relationship-traversal dependencies — `UnitOfMeasureClass` READ is required because `UsageResource.UnitOfMeasureClassId` is a traversal target even though the field itself is non-permissionable; `Contact` READ is required because on orgs with Person Accounts enabled, `Account` READ has an object-permission dependency on `Contact` READ — caught live on an org with Person Accounts). **Not enough alone:** `RateCard`, `RateCardEntry`, `RateAdjustmentByTier` and `BindingObjectRateCardEntry` stay unreadable, whatever object read is granted, until the user also has a Rate Management system permission (run time, design time, manager or admin); `TransactionUsageEntitlement` stayed unreadable even with the run time one. The managed `RatingRunTimeUser` set opens all five; the persona has that set through `RLM_Sales_Representative` [Measured: 2026-12-25, 264, Developer scratch]. **Field permissions**: FLS grants on every permissionable field the USER_MODE queries select or filter on — TransactionJournal create fields (editable) plus Asset (AccountId, Product2Id, LifecycleStartDate, LifecycleEndDate) and Product2 (UsageModelType) read fields. Most other queried objects (ProductUsageResource, UsageResource, AssetRateCardEntry, BindingObjectRateCardEntry, RateCardEntry, RateAdjustmentByTier, TransactionUsageEntitlement, UsageEntitlementBucket, ProductUsageResourcePolicy, UsageOveragePolicy) expose **zero permissionable fields** — object-level READ fully covers their queried fields per platform rules, so no `fieldPermissions` rows exist for them. TransactionJournal omits six fields: two required (ActivityDate, Status) and four non-permissionable (AccountId, ReferenceRecordId, UsageResourceId, UsageType). **No `pageAccesses` or `ApiEnabled`** — controller does not call `getApiSessionId()`. Before this set existed the controller was granted in **no** permission set anywhere in the repo, so its LWC component worked only for an admin. An earlier persona `System.runAs` walk saw `getRatesForAsset`'s `AssetRateCardEntry.RateCardEntryId` lookup throw "No such column" for a non-admin user. Not reproduced on 264 (2026-10-29): the salesrep persona, with this set, loads the asset's rate card and tiers and uploads usage from the Account page. Uploading also needs `UnitOfMeasure` row access, which `set_personas_org_wide_defaults` gives (see *Record sharing*). |
| `RLM_UsageOrchestration` | `utils` | `prepare_quantumbit` step 5 (running user) — **not** assigned to the salesrep persona, deliberately (arbitrary flow launch) | `RLM_UsageOrchestrationController` Apex class access. Starts client-specified autolaunched flows for usage orchestration. **Controller accepts a client-controlled flow API name and launches arbitrary autolaunched flows** — assign only to users who should have this broad capability. **No object or field permissions** (controller performs no SOQL/DML). **No `pageAccesses` or `ApiEnabled`**. Split from `RLM_UsageUploader` per #318 review to isolate the arbitrary-flow-launch capability from the usage-upload capability. Before this set existed the controller was granted in **no** permission set anywhere in the repo. |
| `RLM_UsageDatatables` | `utils` | `prepare_quantumbit` step 5 (running user) · **`prepare_personas` step 9 (salesrep persona — non-admin)** | Apex class access to `RLM_UsageDataController` plus **READ-only** object and field permissions on usage objects (`TransactionJournal`, `UsageSummary`, `UsageBillingPeriodItem`, `Asset`, `UnitOfMeasure`, `UsageEntitlementAccount`, `UsageEntitlementBucket`, `UsageResource`), `Account`, and `Contact` for the `rlmUsageDataTable` LWC component on Account record pages. For the salesrep persona the Usage Summaries and Liable Summaries tables show the account's data, but the **Usage** table (`TransactionJournal`) shows "No records found", even for journals the persona created: the persona sees `TransactionJournal` rows only with View All on the object, which the build doesn't grant (see *Record sharing*). |
| `RLM_RenewalQuotes` | `utils` | `prepare_quantumbit` step 5 (running user) · **`prepare_personas` step 9 (salesrep persona — non-admin)** | `RLM_RenewalAssetLock` Apex class access, Asset read, the Account read that Asset read depends on and the Contact read that Account read depends on, read (not edit) on `OpportunityLineItem.AssetId` and `Asset.CurrentQuantity`, and nothing else. Generate Renewal Quote and Consolidate Renewals call that invocable to lock the root assets being renewed, so two renewals of them run one at a time; it changes nothing and returns nothing. Its query runs `WITH USER_MODE` and selects only `Id`, so Asset read (with the Account and Contact read the platform requires for it) is the whole object grant and the lock needs no field permissions. The two fields are for the flows, which read with the user's own field access: both select the line's asset, and Consolidate Renewals filters the account's assets on their current quantity. Without the first, both actions stop with "No such column"; without the second, Consolidate Renewals does. A user with the set can also read an asset's Current Quantity wherever it is shown, such as the asset page [Measured: 2026-12-27, 264, scratch, as the salesrep persona]. Assigned to the persona because both actions sit on the opportunity page that persona uses, so withholding it leaves visible actions that fault. |
| `DRO_Integrations` | `dro` | `prepare_integrations` step 2, run as `prepare_quantumbit` step 15 (running user) | Principal access to the `BillingSystemExtCredentials` external credential (principal `Billing System Principal`), which both named credentials in `post_integrations` (`BillingSystemNC` and `RLM_MockTax`) share, and nothing else. A DRO callout step that sent through `BillingSystemNC` failed with `SF_DRO_STEP_API_00124` without the grant [Measured: 2026-11-25, 264, scratch, one org]. No shipped step sends through it: the mock provider now answers inside the org. The user who needs it is likely the one who activates the order [inferred; the one measured run had one user, who both activated and held the grant]. Deployed from `unpackaged/post_integrations/` beside the credential, so default builds (tso off) get it. Personas get no Billing principal on either build: neither this set nor `RLM_QuantumBit` (which carries the grant on tso builds) is assigned to them. |
| `RLM_AssetLifecycleActions` | `quantumbit` + `asset_lifecycle_actions` | `prepare_quantumbit` step 17 (running user only; not given to the salesrep persona, see the bundle README) | Read and edit on `Asset.RLM_Renewal_Quantity__c` and `Quote.RLM_Renewal_Quantity_Applied__c` (deployed through the Metadata API, so no profile has them), Apex class access to `RLM_ApplyRenewalQuantity`, and Asset read with the Account and Contact read it depends on. The async renewal quantity flow runs as whoever's change priced the renewal quote, so that user needs the set |
| `RLM_BillingUI` | `billing_ui` | `prepare_billing` step 17 (running user) | Apex class access for the Billing UI controllers, `RunFlow`, and **read-only** access to every object their USER_MODE queries read: billing objects (Invoice, Payment and payment schedules, Dispute, Debit/Credit Memo, Refund, Billing Schedule Group, Billing Milestone Plan, Billing Arrangement, Billing Account, Collection Plan, Transaction Journal and others), plus Account, Contact, Case, Product2, Asset State Period, Usage Resource, Unit of Measure, Legal Entity, Tax Treatment and General Ledger Account. `BillingTreatment` and `AttributeDefinition` are read dependencies (of Billing Milestone Plan and of Asset State Period Attribute). The set still grants Asset read, but no Billing UI query reads Asset since the invoice product summary's unused asset-name lookup was removed; whether to keep that grant is pending review. Read FLS on the permissionable fields those queries select, including `Task.ActivityDate` and `Task.WhatId` for the Collections Dashboard's plan tasks (the platform adds `Event.WhatId`; todo 435). Edit FLS on `InvoiceLine.RLM_Attributes__c` (saved by Invoice Product Summary) and on `Order.RLM_Billing_Arrangement__c` / `Order.RLM_Billing_Profile__c` (edited on the billing_ui Order record page). **Not self-sufficient by design:** the billing objects also need a billing role's user permissions (Billing Access, Milestone Billing Access), and the collections objects need the Collections and Recovery Specialist user permission, which the user license allows only with `BillingAdvancedPsl` (the billing personas get it from the standalone `RLM_BillingCollectionsRead` set, below). Without them a user with only this set reads them as "not supported". Those, Invoice edit and Dispute Item edit come from the role, not this set; `CoreCPQUser`, which the asset attribute query needs, comes from `RLM_BillingUIAssetAttributes` (next row). The Order page's Schedules tab also needs read on Order, which the managed Billing Operations set grants and Billing Admin, Credit Memo Operations and Customer Service do not. `RLM_BillingUIAccessTest` runs the controllers' reads (except the read by order, which `RLM_BillingScheduleGroupControllerTest` covers) as each managed billing role (Admin, Operations, Credit Memo Operations) and as Billing Operations plus the Collections and Recovery Specialist, each with this set. The Invoice Batch Run Monitor sits on the Invoice Batch Run page, which the managed Billing Operations set reads and the managed Billing Admin set does not: a Billing Admin persona gets that read from `RLM_BillingInvoiceDocuments` in its group (todo 292). |
| `RLM_BillingUIAssetAttributes` | `billing_ui` | `prepare_billing` step 17 (running user), with `RLM_BillingUI` | `CoreCPQUser` only. Without it the user-mode Asset State Period Attribute query throws `ExternalObjectException` whenever attribute rows exist, and read on every attribute object does not help (measured on 264, todo 447). The user sees the Invoice Product Summary attribute columns come up empty with no error, and the line attribute save fail. It is a broad Revenue Cloud user permission, and it needs a license that allows it (the Billing license does), so it is kept out of `RLM_BillingUI`, which stays assignable to any user. The build assigns it to the running user only; give it to every billing user who works the Billing UI, alongside `RLM_BillingUI`. |
| `RLM_CollectionsDashboard` | `billing_ui` | `prepare_billing` step 17 (running user), with `RLM_BillingUI` | Opens the Collections Dashboard for a collections user who does not hold `RLM_BillingUI`, together with the managed Billing Collections and Recovery Specialist set and nothing else (self-sufficient beside it, so the dashboard works with `billing_ui` on and `collections` off; `RLM_CollectionsUI` is not needed for it). Grants Apex class access to `RLM_CollectionsDashboardController` (the only class the `rlmCollectionsDashboard` component calls), the `RLM_Collections_Dashboard` tab set to Visible, and, read-only, every read the controller makes that the specialist set lacks: object read on `Case` and `Payment`; field read on `Case.AccountId`, `Case.Subject`, `Case.Description`, `Case.Reason`, `CollectionPlan.AccountId`, `CollectionPlan.Duedate`, `CollectionPlan.ClosedDate`, `CollectionPlan.DaysPastDue`, `CollectionPlanItem.InvoiceId`, `Task.ActivityDate` and `Task.WhatId` (the platform adds `Event.WhatId` with `Task.WhatId`, so the file lists it). Measured on 264 (2026-11-26, todo 435) as a Minimum Access user with the Billing and Billing Advanced licenses and only the specialist set and this set. `DebitMemo` is not granted, by owner decision: reading it needs the Manage Debit Memos user permission (measured), a manage permission too broad for a read-only collections role. The dashboard shows anything it could not read as not available, never as $0.00 or an empty "none", and says why: each unavailable card figure, payment promise summary, plan task list, my-plan list, progress panel and worklist tab carries a reason, `refused` (a USER_MODE refusal, "sObject type ... is not supported" or "No such column ...", measured on 264), shown as "You don't have access to ...", `failed` (any other error, and every failed call), shown as "... could not be loaded. Refresh the page to try again.", or `tooMany` (a read past its row bound: 10,000 rows, or what the call has left of its 50,000 query rows), shown as "Too many records to total here." for a figure or "... to list here." for a list, with the filters that narrow that section; the Total Balance says what it excludes and why (debit memos, refused, for this user). (`RLM_BillingUIAccessTest.collectionsUserCannotReadDebitMemos` pins the refusal, `RLM_CollectionsDashboardControllerTest.reasonFor_tellsARefusalFromAFailure` the reasons, `rlmCollectionsDashboard` Jest the display.) The page, its tab and this set ship together in `unpackaged/post_billing_ui`, because the controller and component do; the UX assembler adds the tab to the Billing - Collections console (`standard__CollectionConsole`) when `collections` is on too, so on an existing org deploy `deploy_post_billing_ui` before `assemble_and_deploy_ux`. A tab deployed through the Metadata API is hidden on every profile, so this set is what shows it. `RLM_BillingUIAccessTest.collectionsUserWithoutBillingUiCanRunTheDashboardReads` runs every controller read as that user; `RLM_CollectionsDashboardControllerTest` loads the dashboard as that user, with and without this set. |
| `RLM_CollectionsUI` | `collections` | `prepare_collections` step 5 (running user) | **Read-only** access to `CollectionPlan`, to `BillingAccount` (the page's Billing Account field is a lookup, and its field grant has no effect for a user who cannot read the object; none of the managed collections sets grants `BillingAccount`, so this set does) and to all 18 permissionable `CollectionPlan` fields the Collection Plan record page (`RLM_Collection_Plan_Record_Page`) shows, so the page works with `collections` on and `billing_ui` off: AccountId, BillingAccountId, ClosedDate, CollectionPlanReasonId, CollectionPlanSegment, ContactId, DaysPastDue, Duedate, FirstCallDateTime, FirstEmailDateTime, FirstSmsDateTime, InitialDueAmount, IsClosed, PromiseToPayCount, RiskScore, Status, TotalTaxAmount and UsageType (AccountId, ClosedDate, DaysPastDue and Duedate overlap with `RLM_BillingUI`, which grants them for its controllers). `Name` and `TotalInvoiceBalance` need no grant (not permissionable). Measured on a 264 org: no managed billing role set grants any of the 18. The only other grants of AccountId, ClosedDate, DaysPastDue and Duedate are on five standard profiles (System Administrator, Standard User, Marketing User, Contract Manager and Solution Manager) and in `RLM_BillingUI`, so a Minimum Access user without `RLM_BillingUI` gets them only from this set. **Not self-sufficient by design:** the collections objects need the Billing Advanced license and the Collections and Recovery Specialist set. `RLM_CollectionsUIAccessTest` proves the grant as a Minimum Access user holding the Billing and Billing Advanced licenses plus the specialist set, and that the specialist set alone lacks it; `tests/metadata/test_collection_plan_page_fields.py` checks the page against the grants offline. Its `InitialDueAmount` read is also the field grant the standard Collections Specialist Console (a tab in the Billing - Collections app) needs for its Collection Progress chart. Help names the field on Collection Plan Item; on 264 it is on `CollectionPlan`. The managed specialist set grants no `InitialDueAmount`, so a collector who works that console holds this set beside it. |
| `RLM_MFG_AAF` | `mfg_aaf` | `prepare_manufacturing` step 14 (running user) | Read, create and edit on `AdvAccountForecastFact`, and edit on its three custom fields. No delete, but `RLM_MFG_scratch` gives it to the same user (read from `ObjectPermissions` on a scratch org, 264, 2026-12-25) |
| `RLM_MFG_Guided_Selling` | `mfg_guidedselling` | `prepare_guidedselling` step 7 (running user) | Read and edit on `Product2` and on its eight `RLM_MFG_` guided selling fields, so that the user can load them. The counterpart of `RLM_Guided_Selling` |
| `RLM_Guided_Selling_Seller` | `guidedselling`, with `qb` or `mfg_guidedselling` | `prepare_personas` step 19 (salesrep user, when `personas` is on) | Part of what a seller needs to run guided selling: read on `OmniProcessCompilation.Content` and `.Sequence`, and Read on the object `OmniInteractionConfig`. No edit. It does nothing without the platform set `OmniStudioExecution`, a seat of its license and the public group `RLM_Guided_Selling_Sellers`, so one task, `grant_guided_selling_access`, gives all of them or none ([Access for sellers](../../unpackaged/post_guidedselling/README.md#access-for-sellers)). `RLM_Guided_Selling`, which also gives edit on the products' answers, stays with the running user |

### Einstein / AI Permission Sets (set `einstein_permission_sets`) -- `einstein: true`

Assigned by `assign_feature_permission_sets` steps 1–2 — build steps 1.16.1–1.16.2 — when `einstein` is on (`SalesCloudEinsteinAll` additionally requires a non-Developer-Edition org).

| Permission Set | Purpose |
|---|---|
| `EinsteinGPTPromptTemplateManager` | Prompt template management |
| `EinsteinGPTSkillManager` | Managing AI skills in the org (assigned when the org has it) |
| `SalesCloudEinsteinAll` | Sales Cloud Einstein features |

### Promotions Permission Sets (set `promotions_permission_sets`) -- on demand

Assigned to the running user by `prepare_promotions` (on demand; no default build runs it), when the org has
them. Both appear only once the Unified Promotions settings are on, and `RevPromotionsManagement` only while
`enableGlobalPromotionsForRevenueCloud` is: no scratch shape turns that one on, so a default build doesn't have the set.

| Permission Set | What It Grants |
|---|---|
| `PromotionDesignerBasic` | Create and manage promotions. Needs a promotions license that can have a single seat; with no free seat the step records a skip |
| `RevPromotionsManagement` | Apply promotions on a quote or order (the line side panel's Promotions tab fails without it). Needs `RevPromotionsManagementPsl`, a core license |

### TSO Permission Sets (set `tso_permission_sets`) -- `tso: true`

Assigned in `prepare_tso` step 4 when `tso` is on, except `ERIBasic` and `EventMonitoringPermSet` (set `template_permission_sets`), which step 5 assigns on every build when the org has them.

| Permission Set | Purpose |
|---|---|
| `ERIBasic` | ERI platform (step 5, every build, when available) |
| `OrchestrationProcessManagerPermissionSet` | Orchestration process manager |
| `EventMonitoringPermSet` | Event monitoring (step 5, every build, when available) |

### Deploy-Only Permission Sets (Not Explicitly Assigned)

These permission sets are stored as metadata in this repository but are not assigned to the running user via `assign_permission_sets`. Most are deployed by standard `post_*` metadata deploy tasks; some (as noted below) are present only for manual deploy. All are available for manual assignment or assignment via persona PSGs, except `RLM_BillingCollectionsRead`, which is never put in a group (a group with it fails to deploy while any holder lacks `BillingAdvancedPsl`) and is assigned next to the persona group.

| Permission Set | Deployed From | Purpose |
|---|---|---|
| `RLM_QB_Admin_Class_Access` | `unpackaged/post_quantumbit/` | Apex class access for QB admin |
| `RLM_Partner_Community_User_Perm_Set` | `unpackaged/post_prm/` | Partner community user FLS; read on the Quote and QuoteLineItem estimated-tax fields only with `quote_est_tax` and `tax`, and on the approval fields only with `approvals`. `Quote.RLM_Approval_Status__c` is read-only and `ApiEnabled` is off; with the external-user check in `RLM_AA_Set_Quote_Status`, a partner cannot set a quote's approval status (todo 560; see the post_prm README) |
| `RLM_BillingCollectionsRead` | `unpackaged/post_personas/` | Read-only collection plans for the billing personas: assigned to a Billing Operations, Billing Admin or Credit Memo Operations user **next to** their persona group (see *Persona PSGs*). Needs `BillingAdvancedPsl` on the assignee |
| `RLM_BillingInvoiceDocuments` | `unpackaged/post_personas/` | Not assigned to any user by the build: it is a component of the `RLM_Billing_Admin` and `RLM_Billing_Operations` persona groups. Invoice Batch Run read with View All (and its scheduler and run-criteria chain), Access Libraries, and the invoice data mappers' reads (Product2, UnitOfMeasure, three Account fields), for invoice documents; see [Billing personas and invoice documents](#billing-personas-and-invoice-documents) |
| `RLM_BillingAccountFieldAccess` | `unpackaged/pre/3_permissionsetgroups/` | A component of `RLM_RCB` and of the billing persona groups (`RLM_Billing_Admin`, `RLM_Billing_Operations`, `RLM_Credit_Memo_Operations`), not assigned on its own; see the `RLM_RCB` table above |
| `RLM_DeleteInvoices` | `unpackaged/pre/3_permissionsetgroups/` | A component of `RLM_RCB` only, not assigned on its own; see the `RLM_RCB` table above |
| `TwinField_Permissions` | `unpackaged/post_context/` | Twin field FLS for context definitions (present in repo; not deployed by any standard task/flow — deploy manually if needed) |

**Partner users need a catalog license as well as `RLM_Partner_Community_User_Perm_Set`.** The build creates no
partner users. A partner who configures products in the Partner Central site also needs the **Product Catalog
Management Partner Community User** permission set license (`ProductCatalogManagementPCPsl`) and the standard
permission set `ProductCatalogManagementPCUser`. The profile and the set already list `ProductDiscoveryUser` and the
catalog permissions; which of `ProductCatalogManagementPCUser`'s permissions matters was not isolated. Without them, configuring a
bundle fails with "An internal server error occurred" (`PRODUCT_DISCOVERY_SERVICE_FAILED`) [Measured: 2026-11-30,
264, TSO-shaped scratch build]. The Partner Community license refuses the sales rep's equivalents. Setup steps:
[`unpackaged/post_prm/README.md`](../../unpackaged/post_prm/README.md#partner-users).

---

## Assignment Order in `prepare_rlm_org`

The following table shows the sequence of all permission-related steps across the full `prepare_rlm_org` flow. Step numbers use `X.Y(.Z)` notation: X is the `prepare_rlm_org` step, Y is the step within that sub-flow, and Z is the step within a further-nested sub-flow (e.g. `assign_feature_psls` / `assign_feature_permission_sets` inside `prepare_core`, or `prepare_approvals` inside `prepare_quantumbit`).

**These numbers are checked, not maintained by hand.** `tests/test_doc_build_steps.py` resolves the flow through CumulusCI and asserts both directions: every step number here points at the task named beside it, and every permission-granting step in the flow appears here. That is why the Flow/Task column spells out the whole path down to the task — it is what makes a row verifiable, and the check fails if a row and the flow disagree. Run it after inserting or removing any flow step, because one insertion renumbers every step after it.

| Step | Flow/Task | What is Assigned | Condition |
|---|---|---|---|
| 1.4 | `prepare_core` > `assign_org_access` | Core RLM PSLs (25) | Always |
| 1.7 | `prepare_core` > `deploy_pre` | Deploy PSG metadata (`deploy_pre`) | Always |
| 1.8.1 | `prepare_core` > `assign_feature_psls` > `assign_org_access` | CLM PSLs (11) | `clm` |
| 1.8.2 | `prepare_core` > `assign_feature_psls` > `assign_org_access` | Einstein AI PSLs (4) | `einstein` |
| 1.8.3 | `prepare_core` > `assign_feature_psls` > `assign_org_access` | `EinsteinAnalyticsPlusPsl` | Always |
| 1.8.4 | `prepare_core` > `assign_feature_psls` > `assign_org_access` | Template org PSLs (23, each when the org has it) | -- |
| 1.9 | `prepare_core` > `recalculate_permission_set_groups` | Recalculate 11 core PSGs | Always |
| 1.10 | `prepare_core` > `assign_org_access` | Assign 11 core PSGs | Always |
| 1.12 | `prepare_core` > `assign_org_access` | Template org permission sets (50, each when the org has it) | -- |
| 1.16.1 | `prepare_core` > `assign_feature_permission_sets` > `assign_org_access` | `EinsteinGPTPromptTemplateManager`, `EinsteinGPTSkillManager` | `einstein` |
| 1.16.2 | `prepare_core` > `assign_feature_permission_sets` > `assign_org_access` | `SalesCloudEinsteinAll` | `einstein` (non-Developer Edition) |
| 1.16.3 | `prepare_core` > `assign_feature_permission_sets` > `assign_org_access` | `UnifiedCatalogAdminPsl` and `UnifiedCatalogDesignerPsl` (groups), each when the org has it | -- |
| 4.8 | `prepare_payments` > `assign_permission_sets` | `RLM_Payments` | `payments` |
| 7.2.3 | `prepare_quantumbit` > `prepare_approvals` > `assign_permission_sets` | `RLM_Approvals` | `approvals` |
| 7.2.5 | `prepare_quantumbit` > `prepare_approvals` > `assign_permission_sets` | `RLM_ApprovalStatusEdit` | `tso` + `approvals` |
| 7.4 | `prepare_quantumbit` > `assign_permission_sets` | `RLM_QuantumBit` | *(none)* |
| 7.5 | `prepare_quantumbit` > `assign_permission_sets` | `RLM_ExpressionSetManager`, `RLM_UtilitiesPermset`, `RLM_DecisionTableManager`, `RLM_RebuildSearchIndex`, `RLM_UsageUploader`, `RLM_UsageOrchestration`, `RLM_UsageDatatables`, `RLM_RenewalQuotes` (every set `post_utils` ships) | `utils` |
| 7.12 | `prepare_quantumbit` > `assign_permission_sets` | `RLM_CALM_SObject_Access` | `quantumbit` + `calmdelete` |
| 7.15.2 | `prepare_quantumbit` > `prepare_integrations` > `assign_permission_sets` | `DRO_Integrations` | `dro` |
| 7.17 | `prepare_quantumbit` > `assign_permission_sets` | `RLM_AssetLifecycleActions` | `quantumbit` + `asset_lifecycle_actions` |
| 10.10 | `prepare_docgen` > `assign_permission_sets` | `RLM_DocGen` | `docgen` |
| 13.17 | `prepare_billing` > `assign_permission_sets` | `RLM_BillingUI`, `RLM_BillingUIAssetAttributes`, `RLM_CollectionsDashboard` | `billing_ui` |
| 13.23.7 | `prepare_billing` > `prepare_billing_portal` > `assign_org_access` | `BillingAdvancedExpCloudUserPsl` (set `billing_portal_licenses`), to the sample portal user (alias `billport`), not the running user | `billing` + `billing_portal` + `billing_portal_deploy` + `qb` + `tax` + `sample_data`, not `refresh` |
| 13.23.8 | `prepare_billing` > `prepare_billing_portal` > `assign_org_access` | `BillingExperienceCloudUser` (set `billing_portal_permission_sets`), to the sample portal user (alias `billport`), not the running user | `billing` + `billing_portal` + `billing_portal_deploy` + `qb` + `tax` + `sample_data`, not `refresh` |
| 14.5 | `prepare_collections` > `assign_permission_sets` | `RLM_CollectionsUI` | `collections` |
| 20.1 | `prepare_tso` > `assign_org_access` | Copilot PSGs (2) | `tso` |
| 20.4 | `prepare_tso` > `assign_org_access` | `OrchestrationProcessManagerPermissionSet` | `tso` |
| 20.5 | `prepare_tso` > `assign_org_access` | `ERIBasic`, `EventMonitoringPermSet`, each when the org has it | -- |
| 22.7 | `prepare_prm` > `assign_permission_sets` | `RLM_PRM` | `prm` + `prm_exp_bundle` + `tso` |
| 22.10.3 | `prepare_prm` > `prepare_prm_pricing` > `assign_permission_sets` | `RLM_PRM_Pricing` | `prm` + `prm_pricing` |
| 23.1 | `prepare_agents` > `assign_org_access` | Copilot PSGs (2) | `agents` |
| 23.10 | `prepare_agents` > `assign_permission_sets` | `RLM_QuotingAgent`, `RLM_QuotingAssistant`, `RLM_BillingEmployeeAgent`, `RLM_ApprovalAgent` | `agents` |
| 23.12 | `prepare_agents` > `assign_permission_sets` | `RLM_AgentAccess`, `RLM_AgentAccessAdmin` (deployed by step 11, `deploy_agent_access`) | `agents` |
| 24.3 | `prepare_constraints` > `assign_permission_sets` | `RLM_Constraints` | `constraints` |
| 25.1 | `prepare_guidedselling` > `assign_permission_sets` | `OmniStudioAdmin`, `ProductCatalogManagementAdministrator` | `guidedselling` |
| 25.3 | `prepare_guidedselling` > `assign_permission_sets` | `RLM_Guided_Selling` | `guidedselling` |
| 25.7 | `prepare_guidedselling` > `assign_permission_sets` | `RLM_MFG_Guided_Selling` (running user) | `mfg_guidedselling` |
| 28.3 | `prepare_large_stx` > `assign_permission_sets` | `RLM_LargeSalesTransaction` (running user) | `large_stx` |
| 29.5 | `prepare_personas` > `assign_personas_sales_rep_psg` | `RLM_Sales_Representative` PSG (salesrep user) | `personas` |
| 29.6 | `prepare_personas` > `assign_permission_sets` | `RLM_QuantumBit_Sales_Representative` (salesrep user). Among its grants: edit on Contract `BillingAddress`, `ContractTerm` and `ShippingAddress` and read on `EndDate`, which the quote's New Contract flow (`RLM_CreateContractFromQuote`, user context) writes or reads after the platform creates the contract (todo 518); and read on `AssetRelationship.RelatedAssetRole`, the role an asset has in its relationship to another, which the Account page's managed assets list filters on | `personas` |
| 29.7 | `prepare_personas` > `assign_permission_sets` | `RLM_LargeSalesTransaction` (salesrep user) | `personas` + `large_stx` |
| 29.9 | `prepare_personas` > `assign_permission_sets` | Four `post_utils` sets (salesrep user). **`RLM_DecisionTableManager`** — the Manager sits on the shared Home page that persona sees, so without this it renders a section that errors on class access. Narrow: class access only, deletes nothing. `RLM_RenewalQuotes` — Generate Renewal Quote and Consolidate Renewals call `RLM_RenewalAssetLock`. Narrow: class access, Asset/Account/Contact read and read on two fields, changes nothing. `RLM_UsageDatatables` — the Account page's View Usage tables (`RLM_UsageDataController`); the Usage (`TransactionJournal`) table stays empty for the persona, see *Record sharing*. Narrow: class access and read on usage objects. `RLM_UsageUploader` — the Account page's Add Usage uploader (`RLM_UsageUploaderController`): user-mode `TransactionJournal` create. `RLM_UsageOrchestration` is not given to the persona | `personas` + `utils` |
| 29.10 | `prepare_personas` > `assign_permission_sets` | `RLM_QuantumBitDemoSetup` (salesrep user) | `personas` + `quantumbit` |
| 29.11 | `prepare_personas` > `assign_permission_sets` | `RLM_Approvals` (salesrep user) | `personas` + `approvals` |
| 29.16 | `prepare_personas` > `assign_permission_sets` | `RLM_AgentAccess` (salesrep user) — the user side of Revenue Cloud agent tool access only; `RLM_AgentAccessAdmin` stays with the running user | `personas` + `agents` |
| 29.17 | `prepare_personas` > `assign_permission_sets` | `RLM_DocGen` (salesrep user) — read on the Quote fields the quote documents print; a field the generating user cannot read comes out empty | `personas` + `docgen` |
| 29.18 | `prepare_personas` > `assign_permission_sets` | `RLM_PRM_QuoteCreation` (salesrep user) — the three partner fields the New Quote button on an opportunity needs; `RLM_PRM_Pricing` stays with the running user | `personas` + `prm` + `prm_pricing` |
| 29.19 | `prepare_personas` > `grant_guided_selling_access` | The `OmniStudioDesigner` license, `OmniStudioExecution`, `RLM_Guided_Selling_Seller` and membership of the public group `RLM_Guided_Selling_Sellers` (salesrep user), all or none: with no free seat the step warns, assigns nothing and passes | `personas` + `guidedselling` + (`qb` or `mfg_guidedselling`) |
| 30.2 | `prepare_manufacturing` > `deploy_post_manufacturing_core` | Deploy the `RLM_MFG_RCA` set and the `RLM_MFG_scratch` PSG | `mfg_core` |
| 30.3 | `prepare_manufacturing` > `recalculate_permission_set_groups` | Recalculate `RLM_MFG_scratch` (set `mfg_core_groups`) | `mfg_core` |
| 30.4 | `prepare_manufacturing` > `assign_org_access` | `RLM_MFG_scratch` PSG (running user) | `mfg_core` |
| 30.13 | `prepare_manufacturing` > `deploy_post_manufacturing_aaf_permissions` | Deploy the `RLM_MFG_AAF` set | `mfg_aaf` |
| 30.14 | `prepare_manufacturing` > `assign_permission_sets` | `RLM_MFG_AAF` (running user) — the forecast facts and their three custom fields. Writing the facts also takes the license in `RLM_MFG_scratch` | `mfg_aaf` |
| 36.3 | `prepare_mcp` > `assign_permission_sets` | `RLM_McpSalesTransactions` (running user) — class access to `RLM_CloneSalesTransaction` only, so a non-admin user authorized on the MCP server can call the CLASSIC-bound clone tool. Every other MCP user needs it assigned separately (`sf org assign permset --on-behalf-of`) | `mcp` + `mcp_custom_server` |
| 36.6 | `prepare_mcp` > `assign_permission_sets_if_present` | `force__HeadlessToolkitManage` (running user) — the platform's set (namespace `force`) to manage the Headless Toolkit for the Salesforce MCP Server; not on a Trialforce source org; an org without the set logs a warning | `mcp`, not `tso` |

---

## Persona PSGs (Optional)

Persona PSGs provide role-based permission groupings for end users. They are deployed by `prepare_personas`, which runs as **step 29 of `prepare_rlm_org`** when the `personas` flag is on (and can also be run standalone via `cci flow run prepare_personas`). Metadata lives in `unpackaged/post_personas/`.

| Persona PSG | Label | Permission Sets |
|---|---|---|
| `RLM_Sales_Representative` | RLM Sales Representative | `BRERuntime`, `CLMRuntimeUser`, `CorePricingRunTimeUser`, `DocGenUser`, `DocumentBuilderUser`, `DROOrderSubmitInitiateUser`, `IndustriesConfiguratorPlatformApi`, `Microsoft365WordUser`, `ObligationUser`, `ProductCatalogManagementViewer`, `ProductDiscoveryUser`, `RatingRunTimeUser`, `RevLifecycleManagementCalculatePricesApi`, `RevLifecycleManagementCalculateTaxesApi`, `RevLifecycleManagementCoreCPQAssetization`, `RevLifecycleManagementCreateContractApi`, `RevLifecycleManagementCreateOrderFromQuote`, `RevLifecycleManagementInitiateAmendmentApi`, `RevLifecycleManagementInitiateCancellationApi`, `RevLifecycleManagementInitiateRenewalApi`, `RevLifecycleManagementPlaceOrderApi`, `RevLifecycleManagementProductAndPriceConfigurationApi`, `RevLifecycleManagementProductImportApi`, `RevLifecycleManagementQuotePricesTaxes`, `RevLifecycleManagementUsageDesignUser`, `UsageManagementRunTimeUser` |
| `RLM_Sales_Operations` | RLM Sales Operations | `BRERuntime`, `CLMRuntimeUser`, `CorePricingRunTimeUser`, `DocGenUser`, `DocumentBuilderUser`, `DROOrderSubmitInitiateUser`, `IndustriesConfiguratorPlatformApi`, `Microsoft365WordUser`, `ObligationUser`, `ProductCatalogManagementViewer`, `ProductDiscoveryUser`, `RatingRunTimeUser`, `RevLifecycleManagementCalculatePricesApi`, `RevLifecycleManagementCalculateTaxesApi`, `RevLifecycleManagementCoreCPQAssetization`, `RevLifecycleManagementCreateContractApi`, `RevLifecycleManagementCreateOrderFromQuote`, `RevLifecycleManagementInitiateAmendmentApi`, `RevLifecycleManagementInitiateCancellationApi`, `RevLifecycleManagementInitiateRenewalApi`, `RevLifecycleManagementPlaceOrderApi`, `RevLifecycleManagementProductAndPriceConfigurationApi`, `RevLifecycleManagementProductImportApi`, `RevLifecycleManagementQuotePricesTaxes`, `RevLifecycleManagementUsageDesignUser`, `UsageManagementRunTimeUser` |
| `RLM_Product_and_Pricing_Admin` | RLM Product and Pricing Admin | `AdvancedConfiguratorDesigner`, `BREDesigner`, `BRERuntime`, `CorePricingAdmin`, `CorePricingDesignTimeUser`, `CorePricingManager`, `CorePricingRunTimeUser`, `IndustriesConfiguratorPlatformApi`, `ProductCatalogManagementAdministrator`, `ProductCatalogManagementViewer`, `ProductConfigurationRulesDesigner`, `ProductDetailsApiCache`, `RevLifecycleManagementCalculatePricesApi`, `RevLifecycleManagementProductAndPriceConfigurationApi`, `RevLifecycleManagementProductImportApi` |
| `RLM_Billing_Admin` | RLM Billing Admin | `RevenueLifecycleManagementBillingAdmin`, `RLM_BillingAccountFieldAccess`, `RLM_BillingInvoiceDocuments` |
| `RLM_Billing_Operations` | RLM Billing Operations | `RevenueLifecycleManagementBillingOperations`, `RLM_BillingAccountFieldAccess`, `RLM_BillingInvoiceDocuments` |
| `RLM_Accounting_Admin` | RLM Accounting Admin | `RevenueLifecycleManagementAccountingAdmin` |
| `RLM_Tax_Admin` | RLM Tax Admin | `RevenueLifecycleManagementBillingTaxAdmin` |
| `RLM_Credit_Memo_Operations` | RLM Credit Memo Operations | `RevenueLifecycleManagementBillingCreditMemoOperations`, `RLM_BillingAccountFieldAccess` |
| `RLM_DRO_Admin` | RLM DRO Admin | `DfoAdminUser` |
| `RLM_Fulfillment_Designer` | RLM Fulfillment Designer | `DFODesignerUser` |
| `RLM_Fulfillment_Manager` | RLM Fulfillment Manager | `DFOManagerOperatorUser` |
| `RLM_Usage_Designer` | RLM Usage Designer | `ProductCatalogManagementViewer`, `RevLifecycleManagementUsageDesignUser` |

**Billing personas and collection plans (owner decision, todo 452).** None of the three billing persona groups (`RLM_Billing_Operations`, `RLM_Billing_Admin`, `RLM_Credit_Memo_Operations`) can read Collection Plan on its own: their managed role sets carry neither Collection Plan read nor the Collections and Recovery Specialist user permission, so the account balance cards show "Status Unavailable" and cannot show promises to pay [Measured: 2026-11-26, 264, scratch, one org, each group with `RLM_BillingUI` and the Billing and Billing Advanced licenses]. A user of any of the three gets the reads from the standalone `RLM_BillingCollectionsRead` set, assigned **next to** the group, plus **`BillingAdvancedPsl`**: the user license refuses that user permission without it. The balance cards also need `RLM_BillingUI` (their Apex classes and reads), which no persona group contains either: a billing persona user who should see the cards is assigned the group, `RLM_BillingUI` and `RLM_BillingCollectionsRead`, with the Billing license and `BillingAdvancedPsl`. A user of the Invoice Product Summary also needs `RLM_BillingUIAssetAttributes` (`CoreCPQUser`, for its Asset State Period Attribute query); the balance cards do not. The set is deliberately in no group: a group containing it fails to deploy ("The user license doesn't allow the permission: CollectionsAndRecoverySpecialist") while any holder lacks Billing Advanced, and keeps its old content [Measured: same org]. The build creates no billing persona users, so assigning the set and the license is the admin's step. Collection Plan's internal org-wide default is Public Read/Write, so these users see every plan [Measured: same org].

### Record sharing

Read, create and edit object permissions above don't grant row access to Private objects (View All and
Modify All do), and some objects need more than their org-wide default. Record access the build adds, and what
it deliberately doesn't:

- `set_personas_org_wide_defaults` (`prepare_personas` step 1) sets the org-wide defaults the sales
  rep persona relies on: Read for the product and configuration objects, Read/Write for Account,
  Asset, Contract and Order, Read/Read for `UnitOfMeasure`, and internal Read for `UsageSummary` and
  `UsageBillingPeriodItem` (the Account page's usage uploader and View Usage tables read them in
  user mode: at Private the persona's upload fails, and it can't see the summaries, which the rating
  pipeline creates owned by the admin).
- The build adds no sharing for `BindingObjectRateCardEntry`, the rates of an asset bound to an account, contract or
  custom object. Its internal default is Private, but when measured it did not follow the rule above. Ownership did not
  decide who read the rows: the sales rep persona, who has no role, read rows owned by the admin and, in a rolled-back
  test on all three kinds of target, rows owned by a non-admin integration user. The same probe hid `IndexRate`, also
  Private, from the persona. Object read on the target did decide: test users with the Rate Management run time
  permission read all rows on accounts with read on Account and none without it, and the same for rows on a custom
  object with read on `BindingObjectCustomExt` [Measured: 2026-12-25, 264, one Developer scratch org]. Not measured: the
  same pair for contracts, or a user who can read the Account object but not that account, as where Account is Private.
  On that org Account and Contract were internal Read/Write and `BindingObjectCustomExt`, which the build doesn't set,
  Read. For a user who can't read the rows the rates are missing with no sign that access is the reason: no Rate Cards
  section, or "No rate cards or entitlement grants found for this asset." if no grants show either.
- The `ExpressionSet` criteria sharing rule `RLM_Constraint_Models_Read`
  (`unpackaged/post_constraints/sharingRules/`, deployed by `prepare_constraints` step 1 when
  `constraints` is on) shares constraint-model Expression Sets (`UsageType = Constraint`) Read with
  **all internal users**. On a cold constraint solver, the first configuration-rules run redeploys
  the models as the running user, so a non-admin needs to see these rows. Pricing procedures and
  other Expression Sets stay Private, as does access for external (Experience Cloud) users.
- Two criteria sharing rules in `unpackaged/post_guidedselling_access/sharingRules/`, deployed by
  `prepare_guidedselling` step 11 → `deploy_post_guidedselling_access` when `guidedselling` is on with `qb` or `mfg_guidedselling`, share guided selling with the public group
  `RLM_Guided_Selling_Sellers`, Read. `RLM_Guided_Selling_Scripts_Read` covers the guided selling OmniScripts,
  and `RLM_Guided_Selling_Questions_Read` covers **every** `AssessmentQuestion`, because no field marks one as
  guided selling. Both objects are Private by default. The build adds only the sales rep persona user to the
  group, and only together with the license and sets above.
- The Docgen Document Template Library membership (`create_docgen_library`, `prepare_docgen`
  step 1, when `docgen` is on): the public group `RLM_DocGen_Template_Users`, seeded with **all
  internal users**, is a member of `DocgenDocumentTemplateLibrary` with the read-only permission
  `RLM DocGen Template Viewer`. Generation reads the template file as the generating user, and only
  library members can read it, so without this only the build admin can generate documents (todo 435).
  Every library permission is off: a member's new version of a library file is refused
  (`INSUFFICIENT_ACCESS_ON_CROSS_REFERENCE_ENTITY`, measured 2026-11-26 on 264). A member also needs the
  **Access Libraries** user permission (`ContentWorkspaces`) to read the files: the Standard User and RLM
  Sales Representative profiles have it, Minimum Access does not. Users of the `RLM_Billing_Admin` and
  `RLM_Billing_Operations` groups get it from `RLM_BillingInvoiceDocuments` (todo 292, see *Billing personas
  and invoice documents*); the other billing persona groups do not get it from this set. Details:
  `docs/guides/docgen-setup.md` → Template Library Access.
- **View All on the invoice batch run objects** (todo 292): holders of `RLM_Billing_Admin` and
  `RLM_Billing_Operations` see every invoice batch run, billing batch scheduler and invoice batch run criteria
  record through `RLM_BillingInvoiceDocuments`, which grants View All on `InvoiceBatchRun`,
  `BillingBatchScheduler` and `InvoiceBatchRunCriteria` (all Private [Measured: 2026-11-26, 264 scratch, EntityDefinition.InternalSharingModel]; the developer guide lists
  no Share object for `InvoiceBatchRunCriteria`, yet its default is still Private). See *Billing personas and invoice
  documents*.
- **Not added: `Opportunity`.** Opportunities stay private. A renewal opportunity belongs to the user whose order
  activation created it. The sales rep persona cannot activate orders, so on an account someone else owns it does not see
  the opportunity until it is [handed over](../../skills/troubleshooting/references/permissions-and-context-errors.md#the-sales-rep-does-not-see-a-renewal-opportunity).
- **Not added: `ServiceContract`.** Service contracts are private, so the sales rep persona cannot open one that someone else
  owns. That persona also cannot read which contract an entitlement belongs to, and has no Activate Orders permission: see
  [what each would take](../../skills/troubleshooting/references/permissions-and-context-errors.md#the-sales-rep-cannot-activate-an-order-or-open-a-service-contract).
- **Not added: `TransactionJournal` (usage records).** Without View All on `TransactionJournal` the
  sales rep persona sees none of its rows, not even the ones it created; Read isn't enough. The object
  has no owner field, `UserRecordAccess` still reports Read, and a direct retrieve by Id returns
  `NOT_FOUND` (checked live on 264, todo 315). The admin sees the rows through the System Administrator
  profile's View All, and so does a user with the standard Accounts Receivables Admin permission set
  (`RevenueLifecycleManagementAccountingAdmin`, which needs the Billing license), whose grant on the
  object includes View All; the Billing license alone doesn't help. View All would let the sales rep
  persona read every account's usage records, so the persona's View Usage **Usage** table stays empty by
  design. The persona can still upload usage and see the rated summaries.

### Billing personas and invoice documents

What a user of `RLM_Billing_Admin` or `RLM_Billing_Operations` needs to generate invoice PDFs, batch
(**Generate Invoice Documents** on an Invoice Batch Run) and on demand (**Generate Invoice Document** on an
Invoice) (todo 292). The access below was measured headlessly, in check-only and post-deploy test runs, mostly as Minimum
Access users holding the Billing license and each group or its content (the text below names the other users
measured), and, for the invoice document data and the live run, as Login As personas through the UI
[Measured: 2026-11-26, 264, scratch builds]. The Invoice Batch Run reads were checked as the group itself, with
the set in `RLM_Billing_Admin` and `RLM_Billing_Operations`: the group methods ran (each created a user) and the
debug log showed a CHECKED line for each group [Measured: 2026-11-26, 264, scratch, post-deploy test run]. That
run logged the previous wording ("CHECKED: RLM_Billing_Admin is Updated"); the class now logs, for example,
"CHECKED: RLM_Billing_Admin (was Updated); asserting its Invoice Batch Run reads". The batch process create (checked as each managed role set plus `RLM_BillingInvoiceDocuments`
and both DocGen sets, not as the group) was asserted the same way: the debug log shows "CHECKED:
RevenueLifecycleManagementBillingAdmin batch process create asserted (setting ENABLED)" and the same for
RevenueLifecycleManagementBillingOperations, so the test reads the setting row and asserts the insert [Measured: 2026-11-26, 264, scratch, post-deploy test run]. **A live persona run found the empty-PDF gap the invoice document data reads close, and a re-run with the shipped sets plus a test app-visibility set gave complete PDFs (on demand on a Minimum Access persona, batch on a Standard User persona); those runs did not control for the data mapper cache (todo 556). Batch generation on a Minimum Access persona does not start, even with the shipped sets plus a test app-visibility set. This is a known limitation (todo 513): none of the user or object permissions Standard User has over Minimum Access started it, in a set or on a minimal custom profile, and no permission was found to add to the set. Standard User is the only non-admin profile measured to work, but it also brings broad CRM permissions unrelated to invoicing (for example Export Reports, Mass Email, and Account and Contact create and edit). So it is not recommended for a billing persona: keep the persona on its minimal profile, where on-demand generation works and batch generation does not start (see *Known limitation* below).**

| Need | Why | How the persona gets it |
|---|---|---|
| Billing license (`RevLifecycleMgmtBillingPsl`) | The managed role set in the group requires it | Assigned with the group |
| DocGen Designer license (`DocGenDesignerPsl`), **`DocGenUser`** and **`DocGenDesigner`** | The groups reach no document generation object at all ("Access to entity 'DocumentTemplate' denied", the same for `DocumentGenerationProcess` and `DocGenerationBatchProcess`). `DocGenUser` opens templates (read) and the on-demand `DocumentGenerationProcess` create, but not the batch create: a user-mode insert of `DocGenerationBatchProcess` is refused with `CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY: DML operation INSERT not allowed on DocGenerationBatchProcess` (one error: status code and message; a user with no DocGen set gets the same code with "Access to entity 'DocGenerationBatchProcess' denied"), the likely cause of the `INSUFFICIENT_ACCESS` the batch action returned for a billing persona with `DocGenUser`, as reported in todo 292 from an earlier fresh build `[inferred: the action itself was not run here]`. `DocGenDesigner` opens it. A persona kept on a minimal profile cannot start a batch anyway (see *Known limitation* below); whether on-demand generation needs `DocGenDesigner` was not isolated. Help names DocGen User for generating, so both sets are assigned; they share the one license | **Assigned next to the group** by an admin; the build creates no billing persona users. Not in the group, for the todo 452 reason: existing holders of the billing groups may lack `DocGenDesignerPsl`, and a group gaining a set whose license a holder lacks fails to deploy (measured for `BillingAdvancedPsl` in todo 452). `RLM_Sales_Representative` and `RLM_Sales_Operations` do carry `DocGenUser`; the build's sales rep user holds that license (checked on the measured org) |
| Invoice Batch Run read, with View All | Batch generation runs from the run record. The managed Billing Admin set grants no access to it ("Access to entity 'InvoiceBatchRun' denied"); the managed Billing Operations set reads it. The object is Private [Measured: 2026-11-26, 264 scratch, EntityDefinition.InternalSharingModel], so read alone shows a user only the runs it owns; View All opens every run. Read and View All on `InvoiceBatchRun` require the same on `BillingBatchScheduler`, which requires the same on a run-criteria object (`InvoiceBatchRunCriteria` here); the deploy refuses each step without the next. None of the three objects has a permissionable field, so the set has no field grants on them | `RLM_BillingInvoiceDocuments`, in `RLM_Billing_Admin` and `RLM_Billing_Operations` |
| Access Libraries (`ContentWorkspaces`) | The template file is in the Docgen Document Template Library and is read as the generating user. A library member without this user permission did not read the `DefaultInvoiceTemplate` file (the only file measured; the other library files `[inferred]`); measured as the managed role set plus `RLM_BillingInvoiceDocuments`, and as Minimum Access users without it, through a recreated library group shape or as direct members, headlessly not as a persona group; live as an `RLM_Billing_Admin` persona on Minimum Access (see below). Minimum Access lacks it; Standard User has it. The managed Billing Admin and Billing Operations sets do not carry it (`PermissionsContentWorkspaces` false on both, measured), so the grant is not redundant for these two personas. The other billing persona groups do not get it from this set: the repo's `RLM Tax Admin` profile enables it, the managed Credit Memo Operations set was checked and lacks it (`PermissionsContentWorkspaces` false), and the managed Tax Admin and Accounting Admin sets were not checked for it | `RLM_BillingInvoiceDocuments`, in `RLM_Billing_Admin` and `RLM_Billing_Operations` only |
| Library membership | The default invoice template's file (`DefaultInvoiceTemplate`, and `RLM_InvoiceTemplate`) is in that library | `create_docgen_library` (all internal users, see *Record sharing*). It runs in `prepare_docgen`, under the `docgen` flag, while the groups deploy in `prepare_personas`, under `personas`: a personas build with docgen off has no membership. An org built before that step was added (todo 435) needs `cci task run create_docgen_library --org <alias>` once |
| Invoice document data | The invoice document's data mappers (`BillingDocumentGenerationGetInvoiceDetails` and `BillingDocumentGenerationTransformInvoiceDetails`, for `DefaultInvoiceTemplate`) read as the generating user: Invoice, InvoiceLineRelationship, InvoiceLine, Account (billing and shipping address, phone), Contact, User (company street, city, phone), ContentDocument, Product2 and UnitOfMeasure. A persona missing a read still gets a Success status, not an error, and a PDF that is **empty, or without addresses**: without Product2 and UnitOfMeasure the PDF was empty, and without the Account fields it had data but no addresses [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons]. Missing reads on Contact, User and ContentDocument were not tested. Product2 and UnitOfMeasure read together fill in the invoice data and lines (either alone does not); the Account billing address, shipping address and phone reads fill in the addresses. The managed Billing Admin set reads Account but not Product2, UnitOfMeasure or those Account fields; the managed Billing Operations set reads Product2 and UnitOfMeasure but not the fields [Measured: 2026-11-26, 264, scratch, check-only probe as Minimum Access users]. Account object read comes from the role sets, so the set adds only the field reads | `RLM_BillingInvoiceDocuments`: Read on Product2 and UnitOfMeasure, read (not edit) on `Account.BillingAddress`, `Account.ShippingAddress` and `Account.Phone` |
| Omnistudio User (`OmniStudioExecution`) with the OmniStudio license (`OmniStudioDesigner`) | When the org has not cached the invoice data mappers' definitions (`OmniDataTransform` and `OmniDataTransformItem` records), generation appears to need the generating user's access to them `[inferred]`. A persona with the shipped sets cannot read those objects at all (a user-mode query reports "sObject type 'OmniDataTransform' is not supported", the same for the item object) [Measured: 2026-11-30, 264 scratch org, run-as probe], and its generation then reports Success with a PDF that is the template frame only. Measured as a Standard User persona with the shipped sets, on demand through the UI: after the Extract data mapper's Description was edited (which dropped its cached definition), its PDF was the frame only, twice; after an admin generated an invoice document (via the API), its next PDF was complete; with Omnistudio User and the OmniStudio license added, its PDF was complete right after the record was edited, twice. With Omnistudio User the persona has read on both objects but its user-mode query returns 0 rows (`OmniDataTransform` is Private and the records are admin-owned), so the runtime's own load is what the permission opens `[inferred]`. A set granting Read on both objects, with no license, did not open them: the user-mode query was still refused [Measured: 2026-11-30, 264 scratch org, run-as probe; no PDF was generated with that set]. That OmniStudio Runtime is the permission that opens them is `[inferred]`. A set carrying the OmniStudio Runtime user permission deploys without a license, but assigning it to a user without the OmniStudio license is refused: "The user license doesn't allow the permission: OmniStudioRuntime" [Measured: 2026-11-30, 264 scratch org, permission set assignment through the API]. The PDF cycle above: [Measured: 2026-11-30, 264 scratch org, Login As persona, UI button]. For a sales rep on the quote mappers, in requests through the API, the same set did not help, with or without a Read share on the two mapper records [Measured: 2026-12-26, 264, Enterprise scratch build], so what the set changes, and the inference above about the runtime's load, stay open. Not measured: batch generation, a Minimum Access persona with the definitions not cached, `RLM_Billing_Operations`, and what else drops the cache | **Assigned next to the group** by an admin, with its license. Not in `RLM_BillingInvoiceDocuments`, which carries no license, and not in the groups, for the todo 452 reason above |
| Lightning Experience User and app access | To use the UI buttons, a persona opens the Invoice Batch Run and Invoice records in Lightning from an app it can see (supplied in the live run, not isolated). The build's own sets in the billing groups (`RLM_BillingAccountFieldAccess`, `RLM_BillingInvoiceDocuments`) grant neither the Lightning Experience User user permission nor app or tab visibility, and the build creates no billing persona users, so the profile and any app set are the admin's step. Whether the managed Billing Admin and Billing Operations sets carry them was not checked | Not from the build's own sets: the admin assigns it (profile or a set); the live run used a separate set |

**Live persona run** [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons]: a Minimum Access persona and a Standard User persona, each holding the Billing and DocGen Designer licenses, `RLM_Billing_Admin` (with this set as it was before the invoice document data reads were added), `DocGenUser` and `DocGenDesigner`, used the UI buttons with `DefaultInvoiceTemplate`.

- **On demand (Generate Invoice Document), Minimum Access persona** (a Standard User persona's on-demand run is below, from todo 513): status Success; the persona owns the generated file and it is shared with the invoice. Before the invoice document data reads were granted, the PDF was the template frame only (no number, dates, lines or totals), while an admin's PDF of a sibling invoice was complete. Granting Product2 and UnitOfMeasure read filled in the invoice data and lines, and the three Account field reads the addresses; with all of them the persona's PDF matched the admin's. Omnistudio User (`OmniStudioExecution` with its license) changed nothing for this persona; that run did not control for the data mapper cache (todo 556).
- **Batch (Generate Invoice Documents on the run), Standard User persona:** completes; the PDF is empty without the data reads and complete with them (addresses, both lines, milestone text).
- **Batch, Minimum Access persona: did not start. [Known limitation, see below]** The `DocGenerationBatchProcess` it creates stays `New` and the run stays In Progress, while an admin's and a Standard User persona's move to `InProgress` at once. Ruled out (the persona held each of these during the attempts): API Enabled; Omnistudio User with its license; and 37 of the 47 user permissions the Standard User profile has and Minimum Access lacks (not counting API Enabled), granted in a permission set. The rest of the bisection is under *Known limitation* below.
- The platform sets `DocGenerationBatchProcess.Description` itself, so the persona needs no field access on it.
- **Re-run with the shipped sets plus a test app-visibility set** [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons], after the invoice document data reads were added to this set and every temporary grant was removed. Each persona held only `RLM_Billing_Admin`, `DocGenUser`, `DocGenDesigner` and the licenses, plus a test app-visibility set, which granted only visibility of two apps, tab visibility for Account, Case and Home, and the Lightning Experience User user permission: no object or field permissions, no Access Libraries and no other user permission:
  - on demand, **Minimum Access persona**, fresh invoice: Success, and the PDF is complete (invoice number, dates, billing and shipping address, phone, line, tax, totals);
  - batch, **Standard User persona**: the batch process went to `InProgress` at once and completed in about 90 seconds (1 generated, 0 failed); the PDF is complete (addresses, lines, milestone text);
  - batch, **Minimum Access persona**, holding the same sets (`RLM_Billing_Admin` with the current set, `DocGenUser`, `DocGenDesigner`, the licenses and the test app-visibility set): the batch process stays `New` and the run stays In Progress, as before [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons]. So a Minimum Access persona's batch does not start with the shipped sets plus a test app-visibility set either.
  - The Minimum Access persona, holding the build's `RLM_Billing_Admin` group, generated a complete PDF from
    `DefaultInvoiceTemplate`, reading the template file through the build's own library membership.
- **Who owns the generated file:** for on-demand generation the persona owns it; for batch generation the file was created by the org's admin user (`ContentVersion.CreatedById`), not the persona (observed once, in the same re-run, Standard User persona). Seen again on a fresh default build: every batch file was created and owned by the org's admin user, and linked to its invoice as Viewer with visibility All Users; a Standard User persona's on-demand file was created and owned by the persona, with the same invoice link [Measured: 2026-11-30, 264 scratch org].
- **A persona opening a batch-generated file:** a Standard User persona holding `RLM_Billing_Admin`, `DocGenUser`, `DocGenDesigner` and the test app-visibility set opened an admin-owned batch file's record page: the preview rendered and Download was offered. [Measured: 2026-11-30, 264 scratch org, Login As persona]. It reaches the file through the file's Viewer link to the invoice it can read `[inferred]`.
- **On demand, Standard User persona:** the button opens a "Generating document..." dialog; the invoice document reached `Success` with the file owned by the persona [Measured: 2026-11-30, 264 scratch org, Login As persona, UI button]. This persona held the shipped sets, including the current `RLM_BillingInvoiceDocuments`, plus the test app-visibility set, so the data reads above were in place; even so, on that org the PDF was the template frame only. No admin had generated an invoice document on that build yet (todo 556). Omnistudio User was tested separately, after a mapper edit (see the table above). Regenerated as the same persona after an admin's generation, the same invoice's PDF was complete [Measured: 2026-11-30, 264 scratch org, Login As persona, UI button].

**Known limitation: of the non-admin profiles measured, batch generation worked only on Standard User** [Measured: 2026-11-30, 264 scratch org, Login As persona, UI button]. On a fresh default build, a persona with the Billing and DocGen Designer licenses, `RLM_Billing_Admin`, `DocGenUser`, `DocGenDesigner` and a test app-visibility set pressed **Generate Invoice Documents** on a new Invoice Batch Run each time. The button creates the batch process directly (no dialog was found after the click), with one `DocumentGenerationProcess` request per invoice: `Waiting` while the batch process stays `New`, `Success` when it runs. Each attempt was read for about two minutes (the first, the baseline, for about one minute); a Standard User persona's batch process moved to `InProgress` within seconds.

| Persona's profile, and what was added | Batch process |
|---|---|
| Minimum Access, the shipped sets and the test app-visibility set, nothing added | Stays `New` |
| Minimum Access, plus the 10 user permissions not tried in todo 292 (View Setup, Export Reports, Import Personal Contacts, Convert Leads, Override Forecasts, Send Email, Mass Email, List Email Send, Transactional Email Send, Remove Direct Message Members) in a set, with the permissions the set needs for them (Run Reports, Edit Tasks, View Roles, Add Direct Message Members; Account and Contact create, read and edit, Lead read and edit, Opportunity read) | Stays `New` |
| Minimum Access, plus create, read, edit and delete on `UserExternalCredential` in a set | Stays `New` |
| Minimum Access, plus every user permission (48) and every object permission (66 objects) the Standard User persona has and the Minimum Access persona lacks, in two sets: 66 objects, plus Product2 and ProductCatalog read, which the deploy required for the Pricebook2 and WebStoreCatalog grants (68 objects) | Stays `New` |
| **Standard User** (control) | `InProgress` at once, then `Completed` (2 generated, 0 failed) |
| The same Minimum Access user, profile changed to **Standard User**, the shipped sets and the test app-visibility set, nothing added | `InProgress` at once, then `Completed` (2 generated, 0 failed) |
| A custom profile created through the API (the 8 user permissions of Minimum Access, no object permissions) with the run's page layout assigned | Stays `New` |
| That custom profile with all 56 user permissions of Standard User on the profile | Stays `New` |
| That custom profile with those user permissions and object permissions on the same 68 objects on the profile | Stays `New` |

So none of the user or object permissions Standard User has over Minimum Access started the batch, whether held in a set or on a minimal custom profile, and the stall is not specific to the Minimum Access profile: a minimal custom profile stalls the same way. Only those permissions were tried: not admin-only permissions, field permissions, tab settings, record type assignments, the build's own custom persona profiles (for example `RLM Tax Admin`), or Billing Operations. Standard User is the only non-admin profile measured to work, but it also brings broad CRM permissions unrelated to invoicing (for example Export Reports, Mass Email, and Account and Contact create and edit). So it is not recommended for a billing persona: keep the persona on its minimal profile, where on-demand generation works and batch generation does not start. On-demand generation works on Minimum Access [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons]; that run did not control for the data mapper cache (todo 556). A stalled batch process can be set to `Canceled` by an admin, and the run's document status then reads Canceled [Measured: 2026-11-30, 264 scratch org]; whether the run can then be generated again was not tried. `RLM_BillingInvoiceDocuments` is unchanged: no permission was found to add to it.

What `DocGenDesigner` opens beyond `DocGenUser` [Measured: same org; user permissions read from `PermissionSet`,
object access from describe as the user]: `DocGenUser` carries the user permissions DocGen Runtime User,
Context Service Runtime and Manage Content Links; `DocGenDesigner` carries **DocGen Designer**, **Context
Service Admin** and Manage Content Links. Both managed billing role sets (Billing Admin, Billing Operations)
already carry Context Service Admin, so for these two personas Designer's real extras are template authoring
(create and edit on `DocumentTemplate` and `DocumentTemplateContentDoc`) and the batch create (create and edit
on `DocGenerationBatchProcess`). Template authoring is the cost of the batch action. The gate on the batch create is the **DocGen Designer** user permission together with create on the
object: a licensed custom set with only that permission is still refused, an object create grant alone is
refused, and the two together allow the insert, without template edit. Whether the batch action accepts that
narrower pair instead of the managed set was not measured, so the managed set is what is documented.

`RLM_BillingInvoiceDocuments` carries no license, so it can sit in `RLM_Billing_Admin` and `RLM_Billing_Operations`: their holders already have
the Billing license. Billing Advanced is not needed for invoice documents.

`RLM_BillingInvoiceDocumentsAccessTest` (`unpackaged/post_personas/classes/`) checks, as Minimum Access users:

- **as the group itself:** the Invoice Batch Run reads. In a deploy that changes the group or its sets the group
  may not read `Updated`, so the test recalculates it with `Test.calculatePermissionSetGroup`, asserts it then
  reads `Updated`, and assigns and checks it. The recalculation was measured in deploys that changed
  `RLM_BillingInvoiceDocuments`; a deploy that first adds the set to the groups (a first install) was not
  measured with it (an earlier check-only deploy of that kind, with the previous class version, did see both
  groups `Outdated` [Measured: 2026-11-26, 264, scratch, check-only probe]). A group in
  `Failed` status, a recalculation that throws, or one that does not reach `Updated` fails the test; there is
  no skip. A probe test, in a deploy that changed the set, saw both groups `Outdated`; the call succeeded and
  they then read `Updated` [Measured: 2026-11-26, 264, scratch, check-only probe]. The current class passed
  14/14 in a check-only deploy that changed only the set's description [Measured: 2026-11-26, 264, scratch,
  check-only]. (An
  API edit of a group's components also leaves it `Updating` for a while `[seen in the todo 292 log,
  2026-10-28, on RLM_RCB, not on the billing persona groups]`.)
- **as the managed role set plus `RLM_BillingInvoiceDocuments`** (the group's content without its field-access
  set): the Invoice Batch Run reads, and with both DocGen sets the batch create, the on-demand create and
  template read. The batch check covers the create only. A Minimum Access user passes it, while its live batch process stays New (the known limitation above). The batch create is a real user-mode insert, the only check that meets the DocGen Designer
  user-permission gate. With batch document generation turned off (an org setting deployed by `docgen`, not
  `personas`) the platform refuses it with `INVALID_INPUT` "Enable the batch document generation setting."
  [Measured: 2026-11-26, 264, scratch, check-only probe]. With batch on and server-side generation off (client-side mechanism) the persona gets `INVALID_INPUT`
  "Enable the server-side document generation setting." [Measured: 2026-11-26, 264, scratch, check-only probe]; batch on with
  server-side off and the server-side mechanism is refused at deploy. The access check answers before the
  setting check in each of the three measured states: a user with no DocGen set and a user with `DocGenUser` but not `DocGenDesigner`
  got `CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY` with batch off, with server-side off and with both on, while the
  `DocGenDesigner` persona got `INVALID_INPUT` naming the missing setting in each off state and succeeded with
  both on [Measured: 2026-11-26, 264, scratch, check-only probe]. So the test reads both settings first
  (`IsBatchDocGnrnEnabled` and `IsServerSideDocGenEnabled`). With no setting row (batch document generation
  not configured, e.g. an org where DocGen was never set up `[inferred: no measured org lacked a row]`) the insert is not attempted and the test logs
  "SKIPPED, NOT CHECKED". The measured org had one setting row and Help speaks of "a Document Generation Setting
  record"; one row is not guaranteed, so the test reads the oldest. With a row and both flags on, any refusal fails; with a row and either flag off, only
  `INVALID_INPUT` is a "SKIPPED, NOT CHECKED" WARN line and any other status code fails. An attempted and
  asserted insert logs "CHECKED: <role> batch process create asserted (setting <state>)". With both flags on, the other settings do not stop the insert: it succeeds with the client-side
  generation mechanism and with an hourly batch percentage limit (`batchDocGnrnPctLimitPerHour`) of 0 [Measured: 2026-11-26, 264, scratch, check-only probe]. It decides by status code and setting, never by message text. The Billing
  Operations run-read, group and DocGen methods pass without the set's grants (the managed Operations set and the
  DocGen sets supply that access); the set itself is checked by the metadata tests, the Billing Admin methods and
  both invoice-document-data reads. In both DocGen methods (Admin and
  Operations) the DocGen assertions check the managed DocGen sets assigned next to the group; the Admin one
  depends on the set only through its run reads, which the Admin run-read method already checks;
- **the invoice document data reads**, as the managed role set plus `RLM_BillingInvoiceDocuments`: a USER_MODE
  read of Product2, UnitOfMeasure and the three Account fields (fails for Billing Admin if the set loses any of
  them, for Billing Operations if it loses a field). Passed in a post-deploy test run with the set and groups
  deployed [Measured: 2026-11-26, 264, scratch, post-deploy test run]; the Billing Operations read passing there
  also shows the managed Operations set reads Account;
- **the set's metadata:** exactly Read and View All on the run chain, exactly Read on Product2 and
  UnitOfMeasure, exactly read on the three Account fields, Access Libraries, and membership of
  `RLM_Billing_Admin` and `RLM_Billing_Operations`. The exact-grant tests passed in the same post-deploy test
  run, with all 14 methods of the class.


It does **not** read the template file. That read depends on org data and configuration (the template, its
library, which members an admin left in `RLM_DocGen_Template_Users`), so it cannot gate a deploy. It was
measured as the managed Billing Admin role set plus `RLM_BillingInvoiceDocuments` (and as Minimum Access users
without that set, and a Standard User), not as a persona group, by check-only probes that recreated the build's
group shape inside the test (a read-only library
permission and a public group holding All Internal Users, as library member): a Minimum Access user with the
Billing Admin role set and `RLM_BillingInvoiceDocuments` read the `DefaultInvoiceTemplate` file through it,
and so did a Standard User, also in a copy of the test class [Measured: 2026-11-26, 264, scratch, check-only probe]. Minimum Access users without Access
Libraries read none of it through the same group shape or as direct members; with only that permission added,
a direct member read it [Measured: 2026-11-26, 264, scratch, check-only probe]. Through the build's own group it was shown live: a Minimum Access persona
holding the build's `RLM_Billing_Admin` group generated a complete PDF from `DefaultInvoiceTemplate` through
the build's library membership [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons].

Nothing in the class fails because Salesforce grants more than today, and it creates no user just to watch
for that. It does fail on an access regression, by design. Each method creates at most one user,
which needs a Salesforce user license, and needs one free seat of each permission set license it assigns: the
Billing license, and `DocGenDesignerPsl` for the DocGen methods. Both seat needs are new to this bundle:
before todo 292 the personas bundle had no Apex, and a deploy that runs local
tests runs every local test in the org, this class included.

Answered by the live persona run: the `DocGenerationBatchProcess.Description` write (the platform sets it);
reading the on-demand output (the persona owns the file, shared with the invoice); bill-to data on the PDF: the
default data mappers read the invoice's Account, not its BillingAccount, so the addresses need the Account field
reads above, now in the set. The persona did not own that Account but could read it, because the personas build
sets Account to internal Read/Write (`set_personas_org_wide_defaults`; Account `InternalSharingModel` ReadWrite
[Measured: 2026-11-26, 264, scratch]); under a Private Account default it would
also need sharing to the Account `[inferred]`. Omnistudio User: these 2026-11-26 runs gave complete PDFs without it, but did not control for the data mapper
cache. With the definitions not cached, Omnistudio User made a Standard User persona's on-demand PDF complete, and so did an admin generating first (see the table above, todo 556).

**Empty invoice PDFs for a persona on a fresh default build** (todo 556, workaround known, cause open) [Measured: 2026-11-30, 264 scratch org, Login As persona, UI button]: on the build's sample standalone invoices (billing schedules with no order), a Standard User persona's batch PDFs and its on-demand PDF were the template frame only (no number, dates, addresses or lines), while an admin's later on-demand PDF of a sibling invoice was complete. For the on-demand PDF, the invoice kind was not the cause. Each of those frame-only PDFs (todo 513's) was generated before the build's first admin generation. The same persona, with the same sets, regenerated the same invoice after the admin's generation and got a complete PDF, and so did a newly created persona on a new standalone invoice. Every object the Extract data mapper queries (Invoice, InvoiceLineRelationship, InvoiceLine, Account, Contact, User, ContentDocument, Product2, UnitOfMeasure), plus BillingSchedule and LegalEntity, returned the same row count in the persona's user mode as in system mode for that invoice [Measured: 2026-11-30, 264 scratch org, run-as probe]. What it could not read were the data mapper definition objects; the Omnistudio User row above has the cycle. That this access is the cause is `[inferred]`; for a sales rep on the quote mappers the same access did not help (see the Omnistudio User row above). The batch PDFs, all generated before the first admin generation, are taken to be the same case `[inferred: batch not re-run]`; whether the persona's access matters for batch generation, whose files the admin user creates, was not measured.

Still open, or not measured:

- **After todo 556:** batch generation with the definitions not cached, with and without Omnistudio User; a Minimum Access persona's PDF with the definitions not cached, with and without Omnistudio User; which permission in Omnistudio User opens the definition objects (OmniStudio Runtime is `[inferred]`); how generation uses the generating user's access (`[inferred]`); and which other events, besides editing the Extract data mapper's Description (other fields, the Transform data mapper), drop the cache; on the quote mappers, saving the Extract and Transform records unchanged brought the empty document back [Measured: 2026-12-26, 264, Enterprise scratch build].

- **Cause of the Minimum Access batch stall** (see *Known limitation* above): not isolated. Untested: admin-only permissions, field permissions, tab settings, record type assignments, the build's RLM persona profiles, Billing Operations, and generating a run again after its stalled batch process is set to `Canceled`.
- **`DocumentGenerationProcess.RequestText` and `ReferenceObject`:** a Minimum Access persona cannot set them on a
  direct insert ("Operation failed due to fields being inaccessible"); the on-demand action succeeded without
  them, but the Help's route of creating the record in a Flow or Apex as the user does need them.
- **The scheduler's Generate invoice documents option** (Billing Batch Scheduler; release note
  `rn_billing_generate_invoice_documents_batch`), which generates documents during the run: not checked for a
  persona-owned or persona-run scheduler.
- **Credit Memo Operations** (`RLM_Credit_Memo_Operations`) is not covered.
- **`RLM_Billing_Operations` was not run live:** only headless role-set and group checks; the live runs held
  `RLM_Billing_Admin`.

On 264 `DocGenUser` does not carry the DocGen Designer user permission (`PermissionsDocGenDesigner` false,
measured). If a later release adds it, `DocGenDesigner`, and the template authoring that comes with it, may no
longer be needed for the batch create; nothing watches for this.

---

## Feature Flag Quick Reference

| Feature Flag | PSLs Assigned | PSGs Assigned | Permission Sets Assigned |
|---|---|---|---|
| *(always)* | Core RLM (25); `EinsteinAnalyticsPlusPsl`; template org PSLs (23, when available) | 11 core PSGs; Unified Catalog (2, when available) | Template org sets (50, when available), `ERIBasic`, `EventMonitoringPermSet` (when available), `RLM_QuantumBit` |
| `clm` | CLM (11) | -- | -- |
| `einstein` | AI (4) | -- | `EinsteinGPTPromptTemplateManager`, `EinsteinGPTSkillManager`, `SalesCloudEinsteinAll` |
| `tso` | -- | Copilot (2) | `OrchestrationProcessManagerPermissionSet` |
| `utils` | -- | -- | `RLM_UtilitiesPermset`, `RLM_ExpressionSetManager`, `RLM_DecisionTableManager`, `RLM_RebuildSearchIndex`, `RLM_UsageUploader`, `RLM_UsageOrchestration`, `RLM_UsageDatatables`, `RLM_RenewalQuotes` |
| `quantumbit` + `calmdelete` | -- | -- | `RLM_CALM_SObject_Access` |
| `approvals` | -- | -- | `RLM_Approvals` |
| `tso` + `approvals` | -- | -- | `RLM_ApprovalStatusEdit` |
| `dro` | -- | -- | `DRO_Integrations` |
| `quantumbit` + `asset_lifecycle_actions` | -- | -- | `RLM_AssetLifecycleActions` |
| `docgen` | -- | -- | `RLM_DocGen` |
| `constraints` | -- | -- | `RLM_Constraints` |
| `prm` + `prm_exp_bundle` + `tso` | -- | -- | `RLM_PRM` |
| `agents` | -- | Copilot (2) | `RLM_QuotingAgent`, `RLM_QuotingAssistant`, `RLM_BillingEmployeeAgent`, `RLM_ApprovalAgent`, `RLM_AgentAccess`, `RLM_AgentAccessAdmin` |
| `guidedselling` | -- | -- | `OmniStudioAdmin`, `ProductCatalogManagementAdministrator`, `RLM_Guided_Selling` |
| `guidedselling` + `personas` + (`qb` or `mfg_guidedselling`) | `OmniStudioDesigner` (salesrep user) | -- | `OmniStudioExecution`, `RLM_Guided_Selling_Seller` (salesrep user) |
| `payments` | -- | -- | `RLM_Payments` |
| `billing_ui` | -- | -- | `RLM_BillingUI`, `RLM_BillingUIAssetAttributes`, `RLM_CollectionsDashboard` |
| `collections` | -- | -- | `RLM_CollectionsUI` |
| `prm` + `prm_pricing` | -- | -- | `RLM_PRM_Pricing` |
| `large_stx` | -- | -- | `RLM_LargeSalesTransaction` |
| `mcp` + `mcp_custom_server` | -- | -- | `RLM_McpSalesTransactions` |
| `mcp`, not `tso` | -- | -- | `force__HeadlessToolkitManage` |
| `mfg_guidedselling` | -- | -- | `RLM_MFG_Guided_Selling` |
| `mfg_core` | -- | `RLM_MFG_scratch` | -- |
| `mfg_aaf` | -- | -- | `RLM_MFG_AAF` |
| `billing` + `billing_portal` + `billing_portal_deploy` + `qb` + `tax` + `sample_data`, not `refresh` | `BillingAdvancedExpCloudUserPsl` (sample portal user) | -- | `BillingExperienceCloudUser` (sample portal user) |

---

## Implementation Notes

1. **PSLs before PSGs** -- Salesforce requires the underlying license before any PSG containing those permission sets can take effect. The flow enforces this by assigning PSLs at `prepare_core` steps 4 and 8, then PSGs at step 10 and the template org permission sets at step 12. The two later PSLs are for other users: the sample billing portal user's `BillingAdvancedExpCloudUserPsl` (13.23.7) comes just before that user's permission set (13.23.8), and the sales rep's `OmniStudioDesigner` (29.19) goes in one request with that user's Omnistudio sets.

2. **PSG recalculation** -- After deploying PSG metadata (`deploy_pre`), the `recalculate_permission_set_groups` task waits for Salesforce to finish calculating PSG status (`Outdated` -> `Updating` -> `Updated`) before assignment. Without this wait, assignment can fail silently.

3. **Tolerant assignment** -- the template org licenses and permission sets are assigned by `assign_org_access` with `tolerant: true`, which logs an assignment the org refuses (for example a set holding a permission unavailable on the target org edition, Enterprise vs. Unlimited) as a warning and continues. The core PSG step (`prepare_core` step 10) is not tolerant: a refused group fails the build. The persona group step still uses `assign_personas_sales_rep_psg`, which extends the standard CCI `AssignPermissionSetGroups` task the same way.

4. **Persona PSGs target end users** -- Deployed by `prepare_personas` (step 29 of `prepare_rlm_org` when the `personas` flag is on; also runnable standalone via `cci flow run prepare_personas`). Designed for end-user role assignment rather than admin provisioning.

5. **Deploy-only permission sets** -- Several permission sets (e.g., `RLM_QB_Admin_Class_Access`, `RLM_Partner_Community_User_Perm_Set`) are deployed as metadata but not auto-assigned to the running user. They are available for manual assignment to specific users or, except `RLM_BillingCollectionsRead`, inclusion in persona PSGs.
6. **Persona assignments are not admin assignments** -- steps 29.5-29.11 and 29.16-29.19 assign to the salesrep user (29.5 and 29.19 through their task's `user_alias: salesrep`, the rest through flow options), so those grants land on a **non-admin** user. `RLM_UtilitiesPermset`, which is destructive, is not among them: the Account Reset is admin-only (todo 397), `prepare_personas` has no step 29.8, and the persona gets no reset grant.
