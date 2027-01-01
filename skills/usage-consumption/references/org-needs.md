# Org needs

<!-- BEGIN GENERATED: org needs (the whole file, by scripts/ai/generate_skill_manifest.py; edit the skill's org_needs key or config/org_needs.json) -->
This skill's commands and scripts read, call or depend on each thing below, so check them before the first one runs. Each query is a read and runs with plain `sf data query` (no Tooling API flag).

| Need | Query | When present | Where it comes from |
|---|---|---|---|
| the qb sample products | `SELECT Id FROM Product2 WHERE StockKeepingUnit = 'QB-DB'` | at least 1 row | Revenue Cloud Base Foundations: the qb sample data (`datasets/sfdmu/qb/en-US/qb-pcm`) |
| the Apex helper and the flow that start the usage orchestration | `SELECT Name FROM ApexClass WHERE Name = 'RLM_UsageOrchestrationController'` and `SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName = 'RLM_OrchestrateUsageManagement'` | 1 row, and 1 row with `IsActive` true | Revenue Cloud Base Foundations: the optional tools bundle and the core metadata (`unpackaged/post_utils`, `force-app`) |
| the Billing license and one billing setup object | `SELECT DeveloperName FROM PermissionSetLicense WHERE DeveloperName = 'RevLifecycleMgmtBillingPsl'` and `SELECT QualifiedApiName FROM EntityDefinition WHERE QualifiedApiName = 'BillingPolicy'` | 1 row, and 1 row | the org's licenses; the object stands for billing being set up. On two scratch orgs the license was present and the billing setup objects were not, and what brings them is not measured |
| the Usage Management license | `SELECT DeveloperName FROM PermissionSetLicense WHERE DeveloperName = 'UsageRunTimePsl'` | 1 row | the org's licenses; a scratch org gets it from the scratch feature `UsageManagement` |
| the Rate Management licenses and one rating object | `SELECT DeveloperName FROM PermissionSetLicense WHERE DeveloperName IN ('RatingDesignTimePsl','RatingRunTimePsl')` and `SELECT QualifiedApiName FROM EntityDefinition WHERE QualifiedApiName = 'RateCard'` | 2 rows, and 1 row | the org's licenses; the object stands for Rate Management being set up. On two scratch orgs the licenses were present and the rating objects were not, and what brings them is not measured |

Fewer rows than shown, or `IsActive` false: the need is not met. Say which need and where it comes from, and do not run the steps that use it until the person chooses. A query that fails: could not tell; say so, and do not count it as present. Unless a row says otherwise, the queries were measured as an admin user; as another user, treat an empty result as could not tell. A met need shows the thing exists, not that the skill will work.
<!-- END GENERATED: org needs -->
