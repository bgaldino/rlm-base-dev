# Partner Relationship Management (PRM) Metadata

This directory contains the baseline Partner Relationship Management metadata for Revenue Cloud Base Foundations: Channel Program custom fields, permission sets, and Experience Cloud site configuration.

## Overview

The baseline PRM feature enables partner-channel setup through:

- Partner account relationships and hierarchies
- Channel program management with discount tiers
- Partner Central community site (rlm1)

PRM pricing-specific fields, flows, decision tables, pricing procedures, and
context extensions live in `unpackaged/post_prm_pricing/` and are deployed only
through the `prm_pricing` feature path.

## Contents

### Custom Fields

**ChannelProgramLevel (3 fields):**

- `RLM_Deal_Expiration_Days__c` - Number field for deal expiration period
- `RLM_Discount_Rate__c` - Number field (0 decimal places) for discount rate
- `RLM_Minimum_Deal_Size__c` - Currency field for minimum deal size threshold

**ChannelProgramMember (3 fields):**

- `RLM_Adjustment_Type__c` - Text field (255 chars) for adjustment type
- `RLM_Adjustment_Value__c` - Number field (2 decimal places) for adjustment value
- `RLM_Discount_Rate__c` - Number field (2 decimal places) for discount rate

### PRM Pricing Extension

The optional `prm_pricing` feature contributes the pricing-specific metadata,
described in [its own README](../post_prm_pricing/README.md):

- Account, Quote, and QuoteLineItem distributor pricing fields
- `RLM_Create_New_Quote` and `RLM_Update_Channel_Program_Member`
- `RLM_Channel_Program_Level_Partner`
- `RLM_PRM_DISTI_Pricing_Procedure`
- `RLM_PRM_Pricing` and `RLM_PRM_QuoteCreation`
- additive PRM pricing context mappings and Tooling API recipe table mappings

See `unpackaged/post_prm_pricing/README.md` for the deployment path and
ownership details.

### Permission Sets (2)

- `RLM_PRM.permissionset-meta.xml` - Grants access to the baseline PRM channel-program fields
- `RLM_Partner_Community_User_Perm_Set.permissionset-meta.xml` - Comprehensive permissions for partner community users (107KB). It holds no grants for the Quote and QuoteLineItem estimated-tax fields, which exist only with estimated tax on. With `quote_est_tax` and `tax` both true, `deploy_post_prm` splices them in at the `<!-- QUOTE_EST_TAX_GRANTS -->` marker (the grants are in `cumulusci.yml`; see `tasks/rlm_deploy_with_fragments.py`); keep that marker. The fields exist only after `prepare_tax` step 6 turns estimated tax on, so `deploy_post_prm` checks that `Quote.TotalPriceWithTax` exists first and deploys without the grants (with a warning) if it doesn't. Run `prepare_tax` before a standalone `prepare_prm` to get them. The read grants on the approval fields work the same way, at the `<!-- APPROVALS_GRANTS -->` marker, when `approvals` is on: the fields ship in `unpackaged/post_approvals`, so run `prepare_approvals` first. With `approvals` on, `deploy_post_prm` also adds the `QuoteLineItem.RLM_Approval__c` column to the site's quote page (`pRMUserQuoteDetailFlex.json`)

### Profile

- `RLM Custom Partner Community User.profile-meta.xml` - Custom partner community profile with 30 user permissions and Apex access

### Experience Cloud Site

**Network:**

- `rlm.network` - Partner Central community (status: UnderConstruction, URL prefix: partners)

**Experience (rlm1):**

- 58 routes and 60 views configured
- Includes record lists, record details, dashboards, opportunities, quotes, accounts, etc.
- Theme: partnerCentralEnhanced
- Variation: quoteDetailPRMUserQuoteDetailFlexPage

Site validation rejects the bundle unless Contact has all three standard
object-scoped pages — `list-003` (`viewContacts`), `detail-003` (`contact`), and
`relatedlist-003` (`contactRelatedList`). A custom `contact-list` page type does
not satisfy the List requirement.

**Navigation:**

- `RLM_Default_Navigation.navigationMenu` - Main navigation menu
- `Default_User_Profile_Menu.navigationMenu` - User profile menu
- `RLM_Default_User_Profile_Menu.navigationMenu` - RLM-specific user profile menu

### Other Assets

- 1 content asset (`quantumBit_rectangle_clean`, the QuantumBit logo)
- ExperienceBundle settings

## Deployment

Deploy this metadata bundle using:

```bash
cci task run deploy_post_prm --org <org-alias>
```

This task is automatically included in the baseline `prepare_prm` flow:

```bash
cci flow run prepare_prm --org <org-alias>
```

The baseline `prepare_prm` flow (main-compatible) includes the following
steps, in order. Step numbers 2, 4 and 5 are unused in `cumulusci.yml`; step 10 runs
the optional PRM pricing extension when `prm_pricing=true`.

- Step 1: create Partner Central community
- Step 3: deploy post_prm metadata
- Step 6: publish Partner Central community
- Step 7: assign permission sets
- Step 8: load QuantumBit PRM data
- Step 9: apply PartnerAccount context extension (`manage_context_definition`)

When `prm_pricing=true`, `prepare_prm` also invokes `prepare_prm_pricing`, which runs
PRM pricing tasks:

- Deploy non-site PRM pricing metadata components from `unpackaged/post_prm_pricing/`
- Ensure PRM pricing recipe table mappings; shared cost-book mapping is owned by
  the core `prepare_expression_sets` path
- Apply additive PRM pricing context extensions
- Assign `RLM_PRM_Pricing`
- Insert `qb-prm-pricing` overlay data when `qb=true`
- Activate PRM pricing expression set versions
- Deactivate, load, verify, and reactivate PRM procedure-plan overlay data when
  `procedureplans=true`

## Data Loading

Sample partner data is loaded via SFDMU:

```bash
cci task run insert_quantumbit_prm_data --org <org-alias>
```

The data plan loads:

- Pass 1: Partner Accounts, Channel Programs, Channel Program Levels
- Pass 2: Enable IsPartner on Accounts, Channel Program Members

**Note:** The baseline `qb-prm` plan does not populate PRM pricing account
self-lookups. `RLM_Primary_Reseller__c` and `RLM_Primary_Distributor__c` live in
the `prm_pricing` bundle and are populated by the `qb-prm-pricing` overlay plan.

## Feature Flags

Enable PRM in `cumulusci.yml`:

```yaml
project:
  custom:
    prm: true                    # Core PRM feature
    prm_exp_bundle: true         # Experience Cloud site content; deploys only with tso on too
    prm_pricing: true            # PRM pricing metadata overlay (decision tables, flows, expression sets)
```

`prepare_prm` runs `deploy_post_prm`
and the `assign_permission_sets` step that assigns `RLM_PRM` only when `prm`, `prm_exp_bundle` and `tso` are all
true. No step assigns `RLM_Partner_Community_User_Perm_Set`. On a default (non-TSO) scratch build, `deploy_post_prm` run by hand
fails on the site content: "couldn't validate componentAttributes in rlm1/views/viewVouchers.json ... attribute
[scope]" [Measured: 2026-11-30, 264].

## Partner Users

The build creates no partner users. To let a partner quote and configure products in the Partner Central site,
set up each partner user as follows. This is what worked on a 264 TSO-shaped scratch build with this bundle
deployed [Measured: 2026-11-30]:

1. Give the partner account's owner a role. On the measured build the admin owned the partner accounts and had
   no role; it was given one before the partner user was created. Creating a partner user without it was not
   tried.
2. Create a contact on a partner account (`IsPartner`), then a user for it on the
   `RLM Custom Partner Community User` profile.
3. Assign `RLM_Partner_Community_User_Perm_Set` (approval status read-only, no API access; see below).
4. Assign the **Product Catalog Management Partner Community User** permission set license
   (`ProductCatalogManagementPCPsl`), then the standard permission set that needs it,
   `ProductCatalogManagementPCUser`. The profile and `RLM_Partner_Community_User_Perm_Set` already list
   `ProductDiscoveryUser` and the Partner Community catalog permissions, but configuring a bundle worked only once
   the license and this set were assigned. Which of the set's permissions matters was not isolated.
5. Set the `rlm` site to Live. `publish_community` left it Under Construction. The site was set Live before
   the partner signed in; whether a partner can sign in to it while it is Under Construction was not tried.

Without step 4, a partner can open a quote and Browse Catalogs, but configuring a bundle fails with "An internal
server error occurred. Ask your Salesforce admin for help." The configure call returns
`PRODUCT_DISCOVERY_SERVICE_FAILED`. With the license and the set, the partner configured QuantumBit Complete
Solution and saved it with its child lines priced.

**A partner cannot set a quote's approval status** (todo 560). Before, `RLM_Partner_Community_User_Perm_Set` let a
partner edit `Quote.RLM_Approval_Status__c` and call the API, and nothing stopped a partner from running the
`RLM_AA_Set_Quote_Status` flow. As the partner, both a user-mode update and that flow (started from Apex) set the
partner's own quote to Approved [Measured: 2026-11-30, 264, Apex run-as test, rolled back]. That marks the quote
Approved without an approval, which would satisfy any guard that reads the status (for example the
Presented/Accepted validation rule pattern in the advanced-approvals skill, which the repo does not ship). Three
changes close it:
- The set has the field read-only, like the internal sales rep sets. The user-mode update is now refused ("fields
  being inaccessible ... RLM_Approval_Status__c").
- The set has `ApiEnabled` off, so a partner cannot reach the API. Calling the flow over REST as a partner was
  not tested.
- The flow ends without updating when its running user is external (see
  [`composable-quote-approvals.md`](../../docs/features/composable-quote-approvals.md#quote-approval-status)).
  Started from Apex as the partner, it now leaves the status unchanged.
  Field security alone did not block it: before this check, the same run still set Approved with the field
  read-only.

[Measured: 2026-11-30, 264, TSO-shaped scratch build] After these changes:
- The partner still configured and saved a bundle.
- A sales rep's Advanced Approvals submission still set the quote to Pending; Automated Process wrote it.
- The partner quote page's **Submit for Approval** is the standard approval action. It answered "No applicable
  approval process was found" for a partner quote at approval level 1. The repo's Advanced Approvals action
  (`RLM_Submit_for_Approval`) is not on the partner page, so partners don't submit to `RLM_Quote_Smart_Approval`
  from the site.
- The site's generic flow page (`/s/flow/RLM_AA_Set_Quote_Status`), opened as the partner before the flow check
  was added, ran the flow but passed it no inputs, and the status stayed blank.

A sales rep gets the matching permissions from `RLM_Sales_Representative` (`PricingDiscovery`,
`ProductCatalogApiAccess`, `ViewProductCatalogObjects`, `DerivedPricing`, `DecimalQuantityRuntime`). The
Partner Community license refuses all five: "The user license doesn't allow the permission". So the partner
needs the license above, not a copy of the rep's grants.

## Pricing Integration Status

The PRM workbook (`Change Log.xlsx`) is now mapped to repository-owned artifacts using the hybrid ownership model:

- **PRM-specific procedure:** `RLM_PRM_DISTI_Pricing_Procedure` is stored in `post_prm_pricing`.
- **Shared/default procedures:** `RLM_DefaultPricingProcedure` remains in `force-app`, and `RLM_Price_Distribution_Procedure` remains in `post_procedureplans`.
- **PRM decision table:** `RLM_Channel_Program_Level_Partner` remains PRM-scoped in `post_prm_pricing`.
- **Cost matrix ownership:** Workbook entry `Cost` maps to shared/default pricing decision-table ownership (existing shared Cost/CostBook decision-table assets), not PRM-local metadata.

This aligns PRM-specific pricing behavior with feature-scoped metadata while avoiding duplication of shared pricing engine assets.

**2026-05-18:** Synchronized `RLM_PRM_DISTI_Pricing_Procedure` from the active
version in source org `chrisRossPRM_may2026`. Source-org Price Adjustment
Schedule and DecisionTable IDs are represented as deploy-time placeholders,
including `__LOOKUPID_RLM_CHANNEL_PROGRAM_LEVEL_PARTNER__` for the PRM-scoped
`RLM_Channel_Program_Level_Partner` matrix.

## Field Synchronization History

**2026-05-15:** Synchronized existing PRM fields with source org `chrisRossPRM_may2026`:

- Fixed `ChannelProgramLevel.RLM_Discount_Rate__c` from type Percent → Number (scale 0)
- Added `trackHistory: false` to all 6 existing fields on ChannelProgramLevel and ChannelProgramMember
- All field definitions now match source org exactly

## Dependencies

- Revenue Cloud (Revenue Lifecycle Management) base packages
- Channel Management standard objects (ChannelProgram, ChannelProgramLevel, ChannelProgramMember)
- Experience Cloud license for Partner Central community
- Revenue Cloud Pricing User PSL for the optional `prm_pricing` extension

## Testing

Validate baseline PRM deployment:

```bash
# Deploy metadata
cci task run deploy_post_prm --org dev

# Run baseline PRM flow
cci flow run prepare_prm --org dev

# Verify fields exist
sf data query --query "SELECT EntityDefinition.QualifiedApiName, QualifiedApiName FROM FieldDefinition WHERE EntityDefinition.QualifiedApiName IN ('ChannelProgramLevel','ChannelProgramMember') AND QualifiedApiName LIKE 'RLM_%'" --target-org dev

# Load sample data
cci task run insert_quantumbit_prm_data --org dev

# Verify data loaded
sf data query --query "SELECT Name, Type, IsPartner FROM Account WHERE IsPartner = true" --target-org dev

# Test idempotency
cci task run test_qb_prm_idempotency --org dev
```

Validate PRM pricing extension (`prm_pricing=true`):

```bash
# Run pricing extension flow directly
cci flow run prepare_prm_pricing --org dev
```

## References

- Design source: Google Sheets document (file ID: 1L3O40ManpD9ppox1CCBxw62e91YmI41yMTl5oEpbA9E)
- Source org: `chrisRossPRM_may2026`
- Integration date: 2026-05-15

## Related Documentation

- [CCI flows reference](../../skills/cci-orchestration/references/flows-reference.md) - See `prepare_prm` flow details
- [SFDMU Data Plans Skill](../../skills/sfdmu-data-plans/SKILL.md) - Data plan authoring guidance
- [Repository Integration Skill](../../skills/repo-integration/SKILL.md) - Feature integration patterns
