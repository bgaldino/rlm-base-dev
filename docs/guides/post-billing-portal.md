# post_billing_portal

Metadata for the Self-Service Billing Portal Experience Cloud site: the `Billing Portal` Network, the
`Billing_Portal1` Aura (Picasso) ExperienceBundle, its NavigationMenu, and the ExperienceBundle and
Communities settings. This is the out-of-the-box "Self-Service Billing Portal" template as retrieved
from a Salesforce Release 262 (Summer '26, API v67.0) org, plus the portability fixes documented in
the README below and three changes for the sample portal user: the Network deploys as Live,
`customer community plus user` is a member profile, and the Communities setting
`enableOotbProfExtUserOpsEnable` is on. Release 264 carries it forward; it has not been re-retrieved
from a 264 template.

The flow below is a build step: it needs a clone with the build toolchain (`build`). If you
were given an org and work with a coding agent, [setup-tiers](../../.cursor/skills/setup-tiers/SKILL.md)
says what your setup can run.

Deploy through the `prepare_billing_portal` flow. When `billing` and `billing_portal` are true, it
creates and publishes the community. When `billing_portal_deploy` is also true, it deploys
this bundle with `deploy_post_billing_portal` before publishing. The task puts the Network's own
sender address in the deploy package in place of the repo's placeholder, so it can also be run on
its own once the community exists.

The portal already carries Posted Invoices, Invoice Line Viewer, Payment Sheet and Payment
Confirmation. The Release 264 "LWR billing components" are the same components, now also available
on LWR sites, so this portal does not need an LWR site. When `billing_portal_deploy` is also true and
the sample accounts are seeded (`qb`, `tax` and `sample_data` on, `refresh` off), the flow also
creates one sample Customer Community Plus user with the Billing Experience Cloud User permission
set, so the portal can be shown as a customer right after a build.

See [`unpackaged/post_billing_portal/README.md`](../../unpackaged/post_billing_portal/README.md) for
contents, the billing components, the sample portal user, known limitations, the naming-derivation rule, PII handling and failure recovery, portability notes, and
deployment/testing commands.
