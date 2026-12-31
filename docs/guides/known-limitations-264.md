# Known Limitations for Release 264

[Home](../../README.md) · [Documentation](../index.md)

What a default Foundations build does **not** set up for Release 264 (Winter '27). Each item below
is a Revenue Cloud feature the demo script or Help describes that this repository does not provision.
Do not assume these work on a freshly built org. Each limitation cites the repository file or
the 264 Help snapshot it is grounded in.

| Area | Not provisioned by the build | Grounding |
|---|---|---|
| [Approvals](#approvals-delegation-slack-and-the-approval-agent) | Delegation, Slack notifications, the Slack connection the Approval Agent needs | 264 Help snapshot (agent presence: `unpackaged/post_agents/README.md`) |
| [Tax](#revenue-standard-tax-engine) | Revenue Standard tax engine extension | `unpackaged/pre/4_tax/`, 264 Help snapshot |
| [Payments](#payment-gateways) | Payment gateway, merchant account, payment method | `datasets/sfdmu/qb/en-US/qb-billing/README.md`, demo script |
| [Billing Forecast and Lockbox](#billing-forecast-console-and-lockbox) | Forecast Console (Data 360), Lockbox reconciliation (Data 360 is inferred from its Data Cloud Architect permission-set requirement) | 264 Help and release-note snapshots |
| [Fulfillment](#time-aware-fulfillment) | Time-awareness in Dynamic Revenue Orchestrator (a Setup toggle; once on, it can't be turned off) | 264 Help snapshot |
| [Quote recommendations](#revenue-insights-and-quote-recommendations) | Promotions for the recommendations that Revenue Insights turns on (`prepare_promotions` runs on demand); Revenue Insights itself on a `tso` build, or without Playwright | `cumulusci.yml`, `skills/promotions/` |

## Approvals: delegation, Slack, and the Approval Agent

The build ships the quote approval flows (see the `advanced-approvals` skill) and an Approval Agent
(`unpackaged/post_agents/aiAuthoringBundles/RLM_Approval_Agent/`, permission set
`RLM_ApprovalAgent`; see `unpackaged/post_agents/README.md`). It deploys by default (`agents: true`
in `cumulusci.yml`; set it false to opt out). The build does not turn on the other 264 add-ons or
connect Slack:

- **Delegation.** Help describes *Use Advanced Approval Delegation* in Approval Settings. Turning it
  on stops delegations configured on user records from applying; reviewers must create Approval
  Delegation records instead. The build does not turn it on; turning it on would change how existing
  user-record delegations apply.
  ([Help](../salesforce/264/help/articles/ind.approvals_turn_on_delegation.htm.md))
- **Slack notifications.** Requires a Salesforce org already connected to a Slack workspace before
  *Notify Reviewers on Slack* and *Notify Submitters on Slack* can be turned on. The build does
  not create that connection.
  ([Help](../salesforce/264/help/articles/ind.approvals_turn_on_slack_notifs.htm.md))
- **Approval Agent in Slack.** Help says to set up Agentforce for Revenue Cloud and connect the agent
  to Slack first. The agent is in the build, but the Slack connection is not, so Slack-based use of
  the agent is not set up.
  ([Help](../salesforce/264/help/articles/ind.rev_agent_approval_agent.htm.md))

The repository contains no setting, metadata or data plan for delegation or for the Slack
notification toggles.

## Revenue Standard tax engine

The build's tax engine is the Apex mock adapter (`unpackaged/pre/4_tax/RLM_MockTaxAdapter.cls`;
`RLM_InvalidAdapter` sits beside it, a fixture for a class that does not implement the adapter interface; each has its own test class). Help
describes extending the Revenue Standard tax engine with a custom metadata type that maps billing
fields to a cloned Revenue Standard Tax Entries decision table
([Help](../salesforce/264/help/articles/ind.billing_extend_revenue_standard_tax_engine.htm.md)). The
build ships no such custom metadata type, no clone of the standard tax decision table and no second
tax engine, so that feature cannot be shown on a default build. Estimated tax on quotes and orders
is also off by default (`quote_est_tax: false` in `cumulusci.yml`).

## Payment gateways

The demo script says Revenue Cloud Billing supports payment methods such as credit card and ACH with
gateways like Stripe and Adyen ([demo script](../enablement/264/qb-demo-script.md)). The build
configures no payment gateway, merchant account or payment method; the only gateway-related data it
loads is the payment retry rules (`datasets/sfdmu/qb/en-US/qb-billing/README.md`). Help states the
payment methods available in the Self-Service Billing Portal depend on the gateway you configure
([Help](../salesforce/264/help/articles/ind.billing_supported_payment_methods_for_the_self_service_billing_portal.htm.md)).
Flows that need a gateway (collecting a payment through a gateway, refunds issued to a gateway,
saved wallets) are not exercised by a default build.

`payments` is on by default (`payments: true` in `cumulusci.yml`; opt out by setting it false). With
it on, the build enables Payments (`enablePayments` in
`unpackaged/post_payments_settings/settings/Payments.settings-meta.xml`), creates the Payments Webhook
site and deploys `unpackaged/post_payments_ext` (`RLM_RefundController` and the `rlmRefundButton`
component, placed on `RLM_Payment_Record_Page`). That refund button calls the Payments refund API, so it
shows on the payment page but needs a configured gateway to refund. No gateway is configured.
Configure a gateway sandbox in the org yourself; never commit gateway keys to this repository.

## Billing Forecast Console and Lockbox

The build turns on Billing Forecast in Billing Settings (`enableBillingForecast`, see
`unpackaged/post_billing/settings/Billing.settings-meta.xml`). Help says that setting lets the org
schedule forecast runs, and that turning it on needs the Billing Admin permission set
([Help](../salesforce/264/help/articles/ind.billing_forecast_enable.htm.md)); the release note adds
that creating and managing forecast schedules needs the Billing Operations User permission set
([release note](../salesforce/264/release-notes/articles/release-notes.rn_billing_forecast.htm.md)).
With the setting on, you create a Billing Forecast Scheduler from Billing Batch Schedulers in the
App Launcher, and a run produces Billing Forecast records
([Help](../salesforce/264/help/articles/ind.billing_forecast_schedule.htm.md)). Nothing runs until
someone creates and activates a scheduler, so enabling the setting by itself starts no forecast run
(inferred from that Help article; not measured on a build). The build does not provision what the
rest needs:

- **Billing Forecast Console.** Help says it uses Tableau Next, needs the Tableau Next Consumer license
  to view it, and requires Data 360 to be enabled and connected, with the Billing Forecast added to,
  or deployed with, the Advanced Billing Bundle. Without Billing Analytics installed, Help says to
  deploy the Common and Advanced Billing Bundles and then install Billing Analytics, and updating
  the bundle needs the Data Cloud Architect permission set
  ([console](../salesforce/264/help/articles/ind.billing_forecast_console.htm.md),
  [Data 360](../salesforce/264/help/articles/ind.billing_forecast_data_360.htm.md)).
- **Lockbox reconciliation.** The 264 release notes say it uses Document AI and requires the Billing
  Admin and Data Cloud Architect permission sets
  ([release note](../salesforce/264/release-notes/articles/release-notes.rn_billing_lockbox_reconciliation.htm.md)).
  The repository contains no Lockbox configuration.

A default build does not provision Data 360; the opt-in `ent-datacloud` org shape enables it
(`orgs/README.md`), but nothing configures the Billing bundles. `ent-datacloud` is not a full-build
shape: it lacks `agentPlatformSettings`, `industriesSettings` and `omniStudioSettings`
(`orgs/README.md`).

## Time-aware fulfillment

The build turns on Dynamic Revenue Orchestrator (`dro: true` in `cumulusci.yml`) but leaves its
time-awareness off, which is also the platform's default. Help says to turn it on in Setup, under
Dynamic Revenue Orchestrator Settings, and that you can't turn it off again
([Help](../salesforce/264/help/articles/ind.dro_time_aware_fulfillment_enable.htm.md)). The repository
contains no setting or metadata for it.

With it off, don't promise these on a default build:

- **Backdated and future-dated amendments, renewals and cancellations.** Help says such a change can
  get the wrong fulfillment action without time-awareness, for example Add instead of Amend
  ([Help](../salesforce/264/help/articles/ind.dro_considerations_for_backdated_changes_in_dynamic_revenue_orchestrator.htm.md)).
- **Ramp deals fulfilled period by period.** Ramp orders and their amendments are still fulfilled, but
  the fulfillment asset keeps no separate state period for each segment
  ([Help](../salesforce/264/help/articles/ind.dro_ramp_deal_decomposition.htm.md)). Help describes later
  periods waiting for earlier ones on a time-aware order
  ([Help](../salesforce/264/help/articles/ind.dro_time_aware_plan_sequence.htm.md)); the ramp article
  states that sequencing without the condition, so test it before you rely on it.
- **Staged assetization of ramp segments.** Help says it is supported only for time-aware fulfillment
  assets ([Help](../salesforce/264/help/articles/ind.dro_time_aware_fulfillment_enable.htm.md)).

To use them, try time-awareness first in an org you can discard. In an org that already has
fulfillment assets, Help says to add the missing state periods for assets that changed over time
before you turn it on
([Help](../salesforce/264/help/articles/ind.dro_time_aware_fulfillment_migration.htm.md)), and to update
orchestration plans that were designed for time-agnostic data.

## Revenue Insights and quote recommendations

The build switches on Setup > Revenue Settings > Revenue Insights with `enable_revenue_insights` (step 4
of `prepare_revenue_settings`). It switches only that switch, and leaves the Data Cloud switch beside it
alone. Revenue Insights turns on without Data Cloud. Once it is on, the `QuoteLineItemRecommendation`
object and the `refreshQuoteRecommendations` action exist (measured on one 264 scratch org). What the
build does not set up:

- **Promotions.** Before promotions are set up, a refresh recommends no promotion: the promotion rows
  answer `Skipped`. On the one fresh build measured, none applied after `prepare_promotions` either, with `quote_id` ([runbook](../../skills/promotions/references/post-spin-runbook.md#apply)).
  `prepare_promotions` sets them up; no build runs it
  (`skills/promotions/references/post-spin-runbook.md`).
- **The per-quote gate.** A quote gets recommendations only with `Quote.IsRevenueRecommendationEnabled`
  true. The build sets it on no quote.
- **A template source build.** The step is skipped with the `tso` flag on.
- **A run without Playwright.** When Playwright is not set up, the step warns, names the command that
  sets it up (`cci task run validate_setup -o auto_fix_ui true`) and changes nothing. Not set up means
  no `.venv-ui`, or a `.venv-ui` without its package, the pinned version or its default browser.
  `RLM_SETUP_UI_PYTHON` can name an interpreter instead, and then no `.venv-ui` is needed. An
  environment that is set up and does not work fails the step, for example when a browser that
  `CHROME_BINARY` names is missing, the browser crashes on start or the check does not finish in 2 minutes.
  A build harness run links the main checkout's `.venv-ui` into its project copy only if it exists when
  the run makes that copy, at the start and on each resume, so a run started before the environment was
  set up warns. After a warning, run `cci task run enable_revenue_insights --org <cci_alias>`.
- **An org whose Revenue Settings page has no Revenue Insights switch.** Step 26 of `prepare_rlm_org`
  fails: "Revenue Insights did not appear within 60 seconds, nor after a reload". Which editions and
  releases lack the switch was not measured; only a 264 Enterprise scratch org was.
- **The other insights.** Insights on amendments and on lines that did not change were not checked
  without Data Cloud; don't promise them on a default build.
