# Self-Service Billing Portal Metadata

This directory contains the Experience Cloud site metadata for the RLM Self-Service Billing Portal: an Aura (Picasso) `ExperienceBundle`, its `Network`, `NavigationMenu`, and the `ExperienceBundle` and `Communities` settings.

## Overview

The Self-Service Billing Portal lets customers view invoices, make payments, and manage cases without an internal login. It uses the same Aura `ChatterNetworkPicasso` Experience Cloud architecture as the Partner Central site (`unpackaged/post_prm/`) — not the newer LWR `DigitalExperienceBundle` used by Payments (`unpackaged/post_payments/`).

This bundle is the out-of-the-box "Self-Service Billing Portal" Experience Cloud template as retrieved from a Salesforce Release 262 (Summer '26, API v67.0) org, plus the portability fixes below and three changes for the sample portal user (see [Customer access](#customer-access)): the Network deploys as Live, `customer community plus user` is a member profile, and the Communities setting `enableOotbProfExtUserOpsEnable` is on. Release 264 carries it forward; it has not been re-retrieved from a 264 template instance, so it is the 262 baseline rather than a 264 template snapshot. No page, theme, or content customization has been layered on top yet — this is the baseline to build on.

### Billing components

The portal already carries the self-service billing components: **Posted Invoices** (Home), **Invoice Line Viewer** (the invoice detail page), **Payment Sheet** and **Express Payments** (Invoice and Payment Details), and **Payment Confirmation** (the payment redirect page). A site created from the 264 template had the same component set when compared [Measured: 2026-11-29, 264, scratch]. The Release 264 "LWR billing components" are these same components, now also offered in the LWR builder palette so any LWR site can use them (Help: `docs/salesforce/264/help/articles/ind.billing_self_service_lwr_components.htm.md`). This portal does not need an LWR site to show them.

## Contents

### Experience Cloud Site

**Network:**

- `Billing Portal.network-meta.xml` - Self-Service Billing Portal community (status: Live, URL prefix: `billing`). Members: the `admin` and `customer community plus user` profiles.

**Experience (Billing_Portal1):**

- Built from the standard "Self-Service Billing Portal" template: home, invoice list/detail, payment/checkout, cases, help center, wallet, register/login routes and views.
- Theme: `selfServiceBillingPortal`
- Branding set: `selfServiceBillingPortal`

**Navigation:**

- `SFDC_Default_Navigation_Billing_Portal.navigationMenu-meta.xml` - Default navigation (Cases, Help Center)

### Other Assets

- ExperienceBundle settings (`enableExperienceBundleMetadata`, mirrors the org-wide setting already deployed in `unpackaged/pre/2_settings/`)
- Communities settings (`enableOotbProfExtUserOpsEnable`: Setup's "Allow using standard external profiles for self-registration, user creation, and login"). Without it, creating a user with the standard Customer Community Plus User profile fails with `FIELD_INTEGRITY_EXCEPTION`.

## Naming

`create_billing_portal` creates the community with `name: "Billing Portal"` (a space, not `BillingPortal`). Salesforce derives the rest from that name:

| Metadata | Name |
|----------|------|
| Network | `Billing Portal` (spaces preserved — the file name **is** the metadata full name) |
| Site (CustomSite, not committed) | `Billing_Portal` |
| ExperienceBundle | `Billing_Portal1` |
| NavigationMenu | `SFDC_Default_Navigation_Billing_Portal` |

All three committed files must agree with the Network Name: the `networks/*.network-meta.xml` file name, the `<site>`/`<picassoSite>` values inside it, and every `navigationMenu-meta.xml`'s `<container>` element. If `create_billing_portal`'s `name` option ever changes, re-derive all of the above the same way (create a throwaway community with the new name, then query the resulting `Network.Name`, `Site.Name`, and `ExperienceBundle` fullName) — don't guess the naming transform.

## Deployment

Use the `prepare_billing_portal` flow so community creation, the required Network email patch,
metadata deployment, placeholder restoration, publication and the sample portal user run in the
correct order. The flow is also invoked as the last step of `prepare_billing`. Every step requires
both `billing` and `billing_portal`:

```bash
cci flow run prepare_billing_portal --org <org-alias>
```

The `prepare_billing_portal` flow runs the following numbered steps:

1. Create Self-Service Billing Portal community (`create_billing_portal`)
1. Patch network metadata (email placeholder) — only when `billing_portal_deploy` is also true
1. Deploy `post_billing_portal` metadata — only when `billing_portal_deploy` is also true
1. Revert network metadata — only when `billing_portal_deploy` is also true
1. Publish Self-Service Billing Portal community
1. Create the sample portal user (`create_billing_portal_sample_user`)
1. Assign it the `BillingAdvancedExpCloudUserPsl` permission set license (`assign_permission_set_licenses`)
1. Assign it the `BillingExperienceCloudUser` permission set (`assign_permission_sets`)

Steps 2-4 are skipped when `billing_portal_deploy` is false: the community is created from the standard template but no custom site content is deployed over it. Steps 6-8 also need `billing_portal_deploy` and the flags of the account they use (`qb`, `tax`, `sample_data`, and `refresh` off).

## Customer access

Per the Self-Service Billing Portal Help
(`docs/salesforce/264/help/articles/ind.billing_self_service_portal_pay_invoices.htm.md`), portal
customers are Customer Community Plus (or Partner Community) users with the **Billing Experience
Cloud User** permission set. Building or customizing the site needs the **Billing Admin**
permission set.

### Sample portal user

Steps 6-8 create one sample customer so the portal can be shown right after a build:

- `create_billing_portal_sample_user` (`scripts/apex/createBillingPortalSampleUser.apex`) creates a
  Customer Community Plus user (profile "Customer Community Plus User", alias `billport`, an
  `@example.org` username and email) for the bill-to contact of the default billing account of
  `Sample Standalone Policyholder`. `seed_billing_arrangement_sample` creates that account earlier
  in `prepare_billing`; see `datasets/sfdmu/qb/en-US/qb-billing/README.md`.
- The bill-to contact must be on that account, and the account must be owned by the user running
  the build. Otherwise the script stops with an error and changes nothing. If another user owns
  it, reassign the account to the build user, or delete it so `seed_billing_arrangement_sample`
  recreates it.
- A Customer Community Plus user needs the account owner to have a role. When the running user has
  none, the script gives it the `CEO` role that `force-app` deploys. It never changes another user's
  role.
- The license comes before the permission set: `BillingExperienceCloudUser` is licensed by
  `BillingAdvancedExpCloudUserPsl`.
- Rerunning the flow creates nothing: the script skips a contact that already has a user, and the
  assign tasks skip existing assignments.

The account's three standalone billing schedules are due from the day of the build, so generating
and posting invoices for them gives the portal user invoices to see (the qb-billing README shows
the generate call). To see the portal as the customer, open the contact and use **Log in to
Experience as User**. Posted Invoices on Home lists the account's posted invoices, and opening one
shows its lines in Invoice Line Viewer.

## PII Handling

`Network.EmailSenderAddress` is immutable after community creation and required by the metadata deploy. The committed `Billing Portal.network-meta.xml` stores the non-PII placeholder `billing-portal-sender@example.com`. `patch_network_email_for_deploy` reads the target org's actual current value and substitutes it into the file for deployment; after a successful deploy, `revert_network_email_after_deploy` restores the placeholder. This is the same pattern `post_prm` uses for `rlm.network-meta.xml`, reusing the same parameterized task classes (`tasks/rlm_community.py`) via `options:` overrides — no new Python code.

If the deployment step fails, CumulusCI stops the flow before the revert step. Restore the placeholder
before committing or rerunning the flow:

```bash
cci task run revert_network_email_after_deploy \
  -o network_meta_xml_path "unpackaged/post_billing_portal/force-app/main/default/networks/Billing Portal.network-meta.xml" \
  -o placeholder_email billing-portal-sender@example.com
```

This local recovery task does not take `--org`. The shared failure-path limitation and proposed
in-memory deployment-transform replacement are tracked in
[`#354`](https://github.com/bgaldino/rlm-base-dev/issues/354).

The retrieved metadata also carried a `newSenderAddress` element (a pending-sender-change artifact set by the org, not required by the deploy) and was dropped entirely rather than placeholdered, matching `post_prm`'s `rlm.network-meta.xml`, which never carries this field either.

## Portability Notes

This metadata is retrieved via `sf project retrieve start --metadata "ExperienceBundle:..." --metadata "Network:..." --metadata "NavigationMenu:..."`, which pulls in whatever the source org's template instance contains. Two fixes are applied to keep that extraction portable and understandable:

- **Embedded Messaging removed.** The "Self-Service Billing Portal" template drops an unconfigured `experience_messaging:embeddedMessaging` component into the Home and Inner theme regions by default. Each instance carries a `scrtUrl` hardcoded to the org's auto-generated SCRT (Salesforce Content Relay Target) domain, which is meaningless on any other org. The component isn't wired to a real Messaging Deployment (no channel reference in its attributes), so removing it costs no functionality. Both occurrences are stripped from `themes/selfServiceBillingPortal.json`, leaving the sibling `forceCommunity:htmlBlock` component in each region untouched. Adding real chat support later requires provisioning an actual Embedded Service Messaging Deployment and re-patching `scrtUrl` at deploy time — it can't be a static placeholder, since it's genuinely per-org.
- **Payment redirect view label repaired.** The retrieved payment-redirect view used a generated
  `__MISSING LABEL__ ... not found` value as both its label and filename. Its route already supplies
  the canonical `Payment Redirect Return` label and references the view by UUID, so the view now uses
  that label and the conventional `paymentRedirectReturn.json` filename without changing its ID,
  component, or route type.

No other portability fixes were needed: `appPageId` references are internally consistent, `enableImageOptimizationCDN` was already `false`, and no `trustedSites` entries or other org-specific domains were found elsewhere in the bundle.

## Feature Flags

Enable the Billing Portal in `cumulusci.yml`:

```yaml
project_config:
  project__custom__:
    billing: true                # Required parent feature
    billing_portal: true         # Create the community
    billing_portal_deploy: true  # Also deploy this bundle and publish with it applied; with qb, tax and sample_data on and refresh off, also create the sample portal user
```

`prepare_billing_portal` is invoked automatically as step 20 of `prepare_billing`, after the sample accounts (step 19) (see the `prepare_billing` entry in `.cursor/skills/cci-orchestration/flows-reference.md`), so it runs as part of `prepare_rlm_org` whenever `billing` and `billing_portal` are true — no separate wiring is needed. Set `billing_portal_deploy` to false to keep the generated standard-template content instead of deploying this bundle; no sample portal user is created then.

## Testing

```bash
# Run the full flow (create, patch, deploy, revert, publish, and the sample portal user when its flags are on)
cci flow run prepare_billing_portal --org dev

# Verify the Network exists with the expected name (Status Live when billing_portal_deploy is true)
sf data query --query "SELECT Name, Status, UrlPathPrefix FROM Network WHERE UrlPathPrefix='billing'" --target-org rlm-base__dev

# The sample portal user holds the Billing Experience Cloud User permission set (1 row; steps 6-8 ran)
sf data query --query "SELECT Id FROM PermissionSetAssignment WHERE PermissionSet.Name = 'BillingExperienceCloudUser' AND Assignee.Alias = 'billport'" --target-org rlm-base__dev

# Confirm the repo file was reverted to the placeholder (should show no diff)
git diff --stat unpackaged/post_billing_portal/force-app/main/default/networks/
```

## Known limitations

- **Payment Sheet and Express Payments render nothing.** Pay opens Invoice and Payment Details, but neither component appears on the page [Measured: 2026-11-29, 264, scratch]. The template leaves their `merchantAccountId` empty, and a build creates no merchant account; the Help's portal payment setup starts with that id. Paying an invoice from the portal needs that setup.
- **Saved Payment Methods for Aura is not placed** on the portal. Release 264 adds it for Aura sites (Help: *Add Saved Payment Methods Component to an Aura Experience Cloud Site*); its component name has not been read from an org, so the bundle cannot carry it yet. The template's Wallet page does not show saved payment methods.
- **Invoice PDF download** needs the **DocGen Runtime Community User** permission set and a public group in the DocGen Document Template Library (same Help article). The sample user gets neither.
- With `billing_portal_deploy` false, no sample user is created: the template's own Network has neither the member profile nor the Communities setting the user needs.

## References

- Structural precedent: `unpackaged/post_prm/README.md` (same Aura ExperienceBundle architecture, same email-placeholder pattern)

## Related Documentation

- [Repository Integration Skill](../../.cursor/skills/repo-integration/SKILL.md) - Feature integration patterns
- [`docs/guides/post-billing-portal.md`](../../docs/guides/post-billing-portal.md) - Short pointer to this README
