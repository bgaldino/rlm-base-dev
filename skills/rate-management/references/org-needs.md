# Org needs

<!-- BEGIN GENERATED: org needs (the whole file, by scripts/ai/generate_skill_manifest.py; edit the skill's org_needs key or config/org_needs.json) -->
This skill's commands and scripts read, call or depend on each thing below, so check them before the first one runs. Each query is a read and runs with plain `sf data query` (no Tooling API flag).

| Need | Query | When present | Where it comes from |
|---|---|---|---|
| the Rate Management licenses and one rating object | `SELECT DeveloperName FROM PermissionSetLicense WHERE DeveloperName IN ('RatingDesignTimePsl','RatingRunTimePsl')` and `SELECT QualifiedApiName FROM EntityDefinition WHERE QualifiedApiName = 'RateCard'` | 2 rows, and 1 row | the org's licenses; the object stands for Rate Management being set up. On two scratch orgs the licenses were present and the rating objects were not, and what brings them is not measured |
| the Usage Management license | `SELECT DeveloperName FROM PermissionSetLicense WHERE DeveloperName = 'UsageRunTimePsl'` | 1 row | the org's licenses; a scratch org gets it from the scratch feature `UsageManagement` |
| the decision table controller and its bulk refresh flow | `SELECT Name FROM ApexClass WHERE Name = 'RLM_DecisionTableManagerController'` and `SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName = 'RLM_Refresh_Decision_Tables_Bulk'` | 1 row, and 1 row with `IsActive` true | Revenue Cloud Base Foundations: the build-support bundle, which every build deploys (`unpackaged/post_build_support`) |

Fewer rows than shown, or `IsActive` false: the need is not met. Say which need and where it comes from, and do not run the steps that use it until the person chooses. A query that fails: could not tell; say so, and do not count it as present. Unless a row says otherwise, the queries were measured as an admin user; as another user, treat an empty result as could not tell. A met need shows the thing exists, not that the skill will work.
<!-- END GENERATED: org needs -->
