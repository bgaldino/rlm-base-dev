# :quantumbit: FY27 Revenue Cloud QuantumBit Script — Winter '27 (Release 264)

> **Generated:** 2026-05-24 by `skills/qb-demo-script/SKILL.md`
> **Source canvas (260):** prior-release Slack canvas (not linked here)
> **Salesforce Release:** 264 (Winter '27) · API v68.0
> **Walked on 264 (2026-12-27):** the steps below were clicked through as an administrator on a default build with the
> QuantumBit data, and corrected to what the org shows. A row marked "Not walked on 264" was not clicked through: it
> still describes the 262 draft, so try it on your org before you rely on it. Other notes in italics say where the walk
> stopped short (a page seen but no payment taken, a command not run).
> **Start in the Revenue Cloud app.** The account, order and invoice pages differ per app: the account's Assets, Billing
> and Usage tabs are on the Revenue Cloud app's page, not on the plain page other apps show.
> **Status:** DRAFT. Requires an SME pass for the rows marked "Not walked on 264" or walked only in part, Known-Bugs population, image capture, and Slack canvas publish.
> **Grounded on:**
> - `docs/enablement/master/qb-scenario-reference.md` (canonical demo data — Infinitech / Global Media accounts, QB-COMPLETE / QB-QRack-750 SKUs, QB Q-Rack 750 / QB Complete Solution / QB Services Project bundles)
> - Prior-release (260) Slack canvas, held in a private maintainer notes repo (source of the 6 persona names + bios; personas are stable release-to-release and **not yet** in `qb-scenario-reference.md` — migration tracked separately so future regenerations don't depend on that private source)
> - `docs/salesforce/264/help/articles/` (1,875-article Help portal mirror; current grounding for 264 checks)
> - `docs/salesforce/262/help/articles/` (935-article Help portal mirror; 262 draft grounding, provenance)
> - `cumulusci.yml` `project.custom` (feature flag defaults)

### How do I get my own copy of QuantumBit?

Jump over to your Solutions contact or [Solutions Workspace](https://www.solutionswork.space/), find the Demos tab and search for **Revenue Cloud - QuantumBit (CDO).** Click the '**Spin Up**' button and fill out the information. Don't forget to run through the [Demo Setup](#demo-setup-required) steps and [Known Bugs & Areas to Avoid](#known-bugs--issues-to-avoid) before diving in!

Latest TFID (Prod): **TBD** *(264 TFID not recorded in this repo; populate when published. The 262.x.x placeholder is retired.)*

**For T&P - DOT files:** populate the Drive folder URL once the 264 deploy is staged *(260 and 262 DOT files are prior-release carry-over)*.

Please provide feedback on demo errors, issues, and missing functionality in the workflow below.

---

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-quantumbit-hero]
:::
:::

::: {.layout}
::: {.column}
### :sf-setup: [Demo Setup [required]](#demo-setup-required)
:::
::: {.column}
### :bug_60: [Known Bugs & Issues to Avoid](#known-bugs--issues-to-avoid)
:::
:::

### :persona: [Demo Personas](#demo-personas)

::: {.layout}
::: {.column}
### :arrow: [Opportunity To Order](#opportunity-to-order)
[Configuration - QB Complete Solution](#opportunity-to-order)
[Configuration - QB Q-Rack 750](#opportunity-to-order)
[Configuration - QB Professional Services Project](#opportunity-to-order)
[Pricing](#opportunity-to-order)
[Ramping & Grouping (NEW: Guided Ramp Schedule with Trials)](#opportunity-to-order)
[Document Generation](#opportunity-to-order)
[Advanced Approvals (NEW: Slack Approvals + Preview UX)](#opportunity-to-order)
[Quoting Agent (Enhanced)](#opportunity-to-order)
[Product Discovery with Constraint Rules (NEW)](#opportunity-to-order)
:::
::: {.column}
### :arrow: [Usage Management & Rating](#usage-management--rating)
:::
:::

::: {.layout}
::: {.column}
### :arrow: [Order Entry, Fulfillment, & DRO](#order-entry-fulfillment--dro)
:::
::: {.column}
### :arrow: [Asset Lifecycle](#asset-lifecycle)
:::
:::

::: {.layout}
::: {.column}
### :arrow: [Invoicing & Billing](#invoicing--billing)
:::
::: {.column}
### :tableaunext2: [Revenue Management Intelligence](#revenue-management-intelligence)
:::
:::

::: {.layout}
::: {.column}
### :arrow: [Payments & Collections](#payments--collections)
:::
::: {.column}
### :contract: [Salesforce Contracts (NEW: Advanced Approvals + Bulk Extraction)](#salesforce-contracts-new-capabilities-in-262)
:::
:::

---

## What's New in 262 (Summer '26)

> These features arrived with 262 and are the background for the "New in 262" notes below. What a 264 default build shows of each is in the click paths. An SME pass must confirm GA, Beta or Preview status against the 264 Help snapshot (`docs/salesforce/264/help/`) before publishing to a consumer-facing canvas.

**Headline highlights (RCA):**
- Accelerated Deal Approvals in Slack
- Guided Ramp Creation with Trials and Prorated Segments
- Constraint Rules in Product Discovery (real-time compatibility enforcement)
- AI-Supported Bulk Contract Extraction
- Enhanced B2B Commerce Interop (Product Variants)
- Streaming Invoice Processing
- Advanced Approvals with Preview UX
- Advanced Approvals for Contracts (multi-stakeholder serial workflows)
- Large Transaction Scale (Beta — successor to 260's 15K Beta)
- DRO Templates (Beta) + DRO & OMS Interop (Beta)

**Headline highlights (RCB):**
- Upgraded Invoice Batch Run
- Billing Settlements Central
- Advanced Amendments
- Amendments with Milestone Billing
- Refund Orchestration
- Collections Agent
- OOB Dunning Template

**Branding note:** some 262-era material still uses "Revenue Cloud Advanced" / "Revenue Cloud Billing". The 264 Help and release notes call the product "Revenue Cloud"; use that name.

---

## Demo Setup [required]

> Verified against `cumulusci.yml` `project.custom`. Setup pages checked on a 264 default build on 2026-12-27; the billing portal steps were not walked.

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-demo-setup-hero]
:::
:::

::: {.layout}
::: {.column}
### Build Catalog Index
On the home page of the Revenue Cloud app, open the **Catalog Index** section and click **Build Catalog Index**.
The page tells you to allow up to 15 minutes.
![placeholder][img-PLACEHOLDER-build-catalog-index]
:::
::: {.column}
### Refresh Decision Tables
In the meantime, navigate back to the Revenue Cloud App Homepage and find the **Decision Tables** section (the Decision Table Manager).
It lists every decision table with a freshness verdict. Click **Refresh all shown** — that is the direct replacement for the old refresh-all flow, and it is enabled straight away. (**Refresh selected** stays disabled until you tick rows, and **Refresh stale only** until something is actually stale.) The component then polls until they finish.
You can also upload your own CSV-based decision tables. **Caveat:** rows loaded with the repo's decision-table scripts before 2026-11-30 were posted without a file-import version, so the lookup didn't match them; the uploader now loads into the version and its rows match in the lookup, but a Price Adjustment Matrix over them hasn't been re-run (see the [decision-tables skill](../../../skills/decision-tables/references/examples-and-platform-facts.md)).
![placeholder][img-PLACEHOLDER-refresh-decision-tables]
:::
::: {.column}
### Approval Emails (optional)
Nothing to turn on for Einstein: after a build, Setup → **Einstein Setup** already shows it on.
There is no 'Einstein for Sales' page with 'Turn On Sales Emails' in Setup on 264.
![placeholder][img-PLACEHOLDER-approval-emails]
:::
:::

::: {.layout}
::: {.column}
### Billing Portal Payment Site (1 of 2) optional
Navigate to Setup → All Sites → Workspaces (for the Self-Service Billing Hub).
Find Administration → Activate.
*(Requires `billing_portal: true` and `billing_portal_deploy: true` in `cumulusci.yml`.)*
![placeholder][img-PLACEHOLDER-billing-portal-1]
:::
::: {.column}
### Billing Portal Payment Site (2 of 2) optional
Navigate to Setup → *All Sites* → *Builder* (for the Self-Service Billing Hub).
Find the Invoice and Payment Details page.
Click the Invoice Payment Options component and fill in the **Merchant ID** field on the right with a Merchant Account that is set up.
Publish your community.
![placeholder][img-PLACEHOLDER-billing-portal-2]
:::
::: {.column}
### Revenue Cloud Agents
Nothing to turn on after a build: Setup → **Salesforce Go** shows **Agentforce for Revenue** as Completed.
The org has the **Approval Agent** and the **Billing Assistant**. It has no quoting agent (see the Quoting Agent section).
![placeholder][img-PLACEHOLDER-rc-agents]
:::
:::

::: {.layout}
::: {.column}
### Slack Approvals Setup
For the Slack Accelerated Deal Approvals feature (per the 264 Help snapshot): first connect the org to your Slack workspace, then from Setup open **Approval Settings** and turn on **Notify Approvers in Slack** and **Notify Submitters in Slack** (the Help calls them "Notify Reviewers on Slack" and "Notify Submitters on Slack"). A build leaves both at **Don't Send**. To post to a shared channel (Advanced Approvals only): find and copy the Slack channel ID (channel details, About tab); if the channel is private, add the Salesforce app to it first. Then, from Setup, open Flows, open the flow that contains the approval step, open the step, set Approver Type to Group or Queue, specify the group or queue, select **Send Approval Notification to Slack Channel**, enter the channel ID in the Slack Channel ID field, and save and activate the flow. *(The two settings were seen on a 264 org. The other steps come from the Help articles: no Slack workspace was connected.)*
**Required for the Approvals demo flow.** Verify against 264 Help: `docs/salesforce/264/help/articles/ind.approvals_slack.htm.md` (related: `ind.approvals_slack_considerations.htm.md`, `ind.approvals_slack_channel_notifications.htm.md`, `ind.approvals_turn_on_slack_notifs.htm.md`).
![placeholder][img-PLACEHOLDER-slack-approvals-setup]
:::
::: {.column}
### Approvers
A build leaves the approver groups empty, so nobody receives the approval request. To show the approval itself, run
`cci task run assign_approver_group_members --org <alias>` once: it makes you a member of the Manager, Director and VP groups (add other users with `-o param1 <username>,<username>`). Without it you can still
submit, preview the route and see the request wait. Members can then get approval emails if the org delivers email (Setup → **Deliverability**).
:::
::: {.column}
### Constraint Rules in Product Discovery
Nothing to turn on after a build. The setting is on the Setup page **Product Discovery Settings**:
**Transaction Preview, Configuration Rules, Product Recommendations, and Auto Save**, and it is already enabled.
![placeholder][img-PLACEHOLDER-product-discovery-constraints]
:::
:::

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-tools-hero]
:::
:::

::: {.layout}
::: {.column}
### :utility-knife: Account Utilities
Navigate to the Account screen and use the action dropdown to find 'Reset Account'. It is for admins only: it shows to a user with Modify All Data and View All Data.
Account utilities allow you to choose which data you would like to clear from your account.
![placeholder][img-PLACEHOLDER-account-utilities]
:::
::: {.column}
### Usage Management Tool
Navigate to Usage Tab on Account → Add Usage.
Select Asset → Single Entry or CSV Upload. For a Single Entry, first set the *Transaction Date*, which starts at today, to a day in a period that ended more than three days ago, then press Upload Usage. A CSV takes its dates from the file (the same rule applies to them); press Confirm Upload. To show a grant or commitment being used, pick a day in the asset's first billing period. The asset must have started before that day. Record on the day the asset is built, before midnight in the org's default time zone and before anyone presses Process Usage: a run closes the periods that are past their wait ([how to build one, and when to record](../../guides/usage-consumption-runbook.md#step-1--build-a-backdated-asset)).
Press Process Usage once, after the usage is recorded. It starts the whole chain of jobs (*can take 15 minutes or more*) for every account in the org. The button stays enabled while they run; don't press it again yet.
Press **Monitor Workflow Services** on the same card and refresh the list. The jobs have finished when a *Create Liable Summary_v4* that started after your press is Completed. If a job failed, or none is running and that one is still not listed after a few minutes, the run may have stopped early `[inferred]`: see the usage runbook.
Then open View Usage. If usage you recorded is still Pending, press Process Usage again.
*(Walked on 264 on 2026-12-28: Process Usage and Monitor Workflow Services, as an administrator. Not walked: loading usage and View Usage.)*
![placeholder][img-PLACEHOLDER-usage-management-tool]
:::
::: {.column}
### Create Ramp Schedule
Navigate to an empty quote → **Create Ramp Schedule**.
The dialog proposes a complete schedule: a 30-day trial at 100% discount, three yearly segments and a prorated last one (40 months). Edit *Ramp Schedule Name*, *Segment Type* (Annual or Custom), *Start Date*, *Duration*, *Trial Segment*, and the discount or uplift per segment (*as needed*) → **Create**.
Add Products to first ramp segment (*will be displayed option upon save to add to current & subsequent segments or only first segment*) → Reprice All. *(Adding products to segments: not walked on 264.)*
![placeholder][img-PLACEHOLDER-create-ramp-schedule]
:::
:::

::: {.layout}
::: {.column}
**Quick Quote**
On an account, click the **Quick Quote** button at the top right.
*Opportunity and quote records get auto-created, as well as standard pricebook defaulted, immediately bringing you to the quote record.*
![placeholder][img-PLACEHOLDER-quick-quote]
:::
:::

---

## Known Bugs & Issues to Avoid

> Checked on a 264 default build on 2026-12-27 where a line says so. An SME pass must still add new items from the 264 release notes and the active issue tracker.

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-bugs-hero]
:::
:::

:white_check_mark: **WORKS ON 264 — Manage Header Adjustment:** with the default QuantumBit pricing procedure, a 10% header adjustment took a quote from USD 88,000 to USD 79,200 and lowered the net price of every line (2026-12-27).

:x: **Open Configure on an older org:** on an org built before the promotions setting was corrected, **Configure** stops with "no active Promotions Rule Library". See [Open the configurator on an org you already built](../../guides/whats-new.md#open-the-configurator-on-an-org-you-already-built).

:x: **No Write Off button on the invoice:** a build ships the action but puts it on no invoice page. Use the command in [Write off an invoice](../../guides/quote-to-cash-runbook.md#write-off-an-invoice).

:x: **CARRY-OVER — VERIFY:** Delta Pricing for Quote and Orders — the setting is on after a 264 build; whether the 258-era bugs are gone was not checked

:x: **CARRY-OVER — VERIFY:** Advanced Transaction Detail Line Pricing — the setting is on after a 264 build; whether the 258-era bugs are gone was not checked

:white_check_mark: **RESOLVED ON 264 — QuantumBit Complete Solution → Create Order:** an earlier API investigation found that the bundle's *root* line could be left without an End Date or term, so **Create Order** failed with "Pricing Term Count must be greater than zero". On a fresh 264 org (Oct 2026) the click path in this script gives the root its term (End Date one year out, Term 1 Annual) and Create Order succeeds. If you ever do see that message, set **End Date** (or **Subscription Term**) on the QuantumBit Complete Solution root line, click **Reprice All**, then **Create Order** again.

:warning: **POPULATE FROM RELEASE NOTES:** SME pass against the 264 release notes for new bugs and Beta-feature limitations.

---

## Demo Personas

> Sourced verbatim from the prior-release (260) Slack canvas, held in a private maintainer notes repo. Personas are stable across releases. Migration of the persona inventory into `docs/enablement/master/qb-scenario-reference.md` is tracked as a follow-up so future regenerations don't depend on a local-only artifact.

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-personas-hero]
:::
:::

::: {.layout}
::: {.column}
### Edgar Fallon
![placeholder][img-PLACEHOLDER-persona-edgar]
As the Chief Financial Officer (CFO) of QuantumBit, Edgar Fallon is responsible for overseeing all financial aspects of the company. His role involves managing financial planning, budgeting, and forecasting to ensure the company's long-term financial stability and growth. Edgar also oversees financial reporting, ensuring compliance with regulatory requirements and providing accurate and timely financial information to stakeholders. Additionally, he plays a key role in strategic decision-making by providing financial analysis and guidance to the executive team, helping to drive the company's overall success and profitability.
:::
::: {.column}
### Kristen O'Reilly
![placeholder][img-PLACEHOLDER-persona-kristen]
Kristen is an Account Executive at QuantumBit who loves collaborating with her team members and ensuring customers are successful on QuantumBit's platform. She's been at the company about a year and has seen rapid growth take place. In this economic environment she knows it's important to be able to do more with less to grow revenue and keep existing customers happy.
:::
::: {.column}
### Anne Wei
![placeholder][img-PLACEHOLDER-persona-anne]
Anne Wei's role in Sales Ops at QuantumBit involves supporting the sales team and ensuring smooth operations within the sales department. Anne plays a crucial role in supporting the sales team and driving business growth at QuantumBit through data analysis, process improvement, and cross-functional collaboration.
:::
:::

::: {.layout}
::: {.column}
### Shaun Holter
![placeholder][img-PLACEHOLDER-persona-shaun]
As a Renewals Manager at QuantumBit, Shaun is responsible for managing the overall renewal process for customers. His role involves proactively engaging with existing customers to ensure timely renewals, negotiating terms and pricing, and collaborating with sales and customer success teams to maximize customer retention and revenue growth.
**USE CASE:** Shaun's Renewal flow now leverages **Early Renewal for Ramped Asset**: start a new (often larger/longer) subscription ahead of schedule, replacing the remainder of an existing ramp schedule.
:::
::: {.column}
### Beth Henderson
![placeholder][img-PLACEHOLDER-persona-beth]
Beth's role on the Order Management team at QuantumBit involves processing and managing customer orders for the company's various products. She ensures accuracy in order processing, coordinates with various departments such as sales, inventory management, and shipping to fulfill orders efficiently, and handles any inquiries or issues related to orders from customers. In addition, she monitors order trends to identify potential bottlenecks or process improvements and collaborates with operations to streamline workflows.
**USE CASE:** Beth follows an activated order through **Dynamic Revenue Orchestrator**: decomposition and the orchestration plan. (DRO & OMS Interop, Beta, is not set up by a build.)
:::
::: {.column}
### Jeane Claude Perrier
![placeholder][img-PLACEHOLDER-persona-jeane-claude]
Jean Claude manages billing processes to ensure accurate invoicing, revenue recognition, and customer satisfaction, while collaborating with teams like Sales, Finance, and Customer Success.
**USE CASE:** Jeane Claude's Billing flow now leverages **Streaming Invoice Processing**, **Upgraded Invoice Batch Run**, and **Refund Orchestration**.
:::
:::

---

## Opportunity To Order

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-opp-to-order-hero]
:::
:::

> **What's new in 262:** Product Discovery with Constraint Rules (real-time compatibility enforcement, auto-save, transaction preview), Product Variants in Quotes & Orders, Group and Ramp Segment Scope Rules (Configurator), Approval Preview UX, Slack Approvals.

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|- Open the **Revenue Cloud** app and click **Accounts**<br><br>- Click on the **Infinitech** account|Hi, I'm Kristen an Account Executive at QuantumBit. Conversations with **Infinitech** are progressing extremely well, and they would like to receive a budgetary quote.<br><br>As you can see by the looks of this account, **Infinitech** is a new prospect, so we don't have a lot of information about them yet, but our quote information will drive a wealth of valuable data when it's complete. But first, I must create an opportunity.|![placeholder][img-PLACEHOLDER-account-infinitech]|
|- Click **New Opportunity** (button at the top right; the form is prefilled) and **Save**<br><br>- You stay on the account: open the opportunity from the link in the confirmation|I'll begin by completing any essential information about this opportunity.<br><br>This step is crucial as it lays the groundwork for the tailored quote the customer has requested.|![placeholder][img-PLACEHOLDER-create-opportunity]|
|- Click "**New Quote**" (top right)|Revenue Lifecycle Management eliminates the need for Deal Desk or cumbersome spreadsheets by integrating everything directly with the opportunity.<br><br>To start the quoting process, I click on "New Quote".|![placeholder][img-PLACEHOLDER-new-quote]|
|- The Quote Name is filled in ("New Quote For Infinitech"); change it if you like and click "Save"<br><br>- You stay on the opportunity: open the quote from its **Quotes** related list|Salesforce has populated most of the important information for me, leaving room for additional input where it matters.<br><br>Upon saving, the quote is generated and attached to the opportunity. Now I'm ready to start adding products.|![placeholder][img-PLACEHOLDER-save-quote]|
|- Click the **Browse Catalogs** button<br><br>- In **Choose Price Book**, confirm '**Standard Price Book**' and click **Save**|As I browse the catalog, I will first be prompted to select a Price Book, so that the relevant prices will be displayed for the products. **NEW in 262:** Product Discovery now enforces Constraint Rules in real time as you browse — incompatible products surface inline, recommendations appear as you select.|![placeholder][img-PLACEHOLDER-browse-catalog]|
||Once I've selected the appropriate Price Book, the catalog browser opens and I can switch to the catalog I want to explore.|![placeholder][img-PLACEHOLDER-select-catalog]|
|## :solution-found: Product Configuration - QuantumBit Complete Solution|||
|- The catalog browser opens on the '**QuantumBit Software**' catalog (switch catalogs with the selector at the top right)|As a QuantumBit Account Executive, I have a large product catalog to choose from, but RLM makes it easy to find the exact product suite I'm looking for.|![placeholder][img-PLACEHOLDER-software-catalog]|
|- Select the 'Bundle' category<br><br>- Find the "**QuantumBit Complete Solution**" (SKU: **QB-COMPLETE**)<br><br>- Choose the Buying Option for your product by clicking the Price Tag icon, choosing an option, and hitting '**Add**'<br>('TermDefined Annual' is preselected; keep it, it keeps amendments simple)<br><br>- Adding the product saves it to the quote (a confirmation appears); click **Close** to return to the quote<br><br>- The quote now has 5 lines and a total of USD 91,000: the bundle, QuantumBit Database, API Access Requests (AEH) x 100, QB API Management Solution, Professional Services Daily Rate x 250|At QuantumBit, we have a lot of products in our catalog where in the past accurately selecting what I needed for a quote required tribal knowledge. By selecting the appropriate category, I can quickly filter through the product catalog to easily find what my customer needs and how they want to buy.|![placeholder][img-PLACEHOLDER-qb-complete-add]|
|- Once the quote has been updated and the products appear on the **Quote Lines** tab, click the dropdown next to the 'QuantumBit Complete Solution' parent line item, and choose '**Configure**'<br><br>_The Configure rows, and the Q-Rack 750 rows after them, change the quote. The figures in the later rows (USD 88,000, the invoice, the order and plan counts) are for the bundle as added: to match them, leave Configure with **Cancel** and do not add the server, or show both on a second quote._|I've selected the product my customer needs but I need to go and configure this to their specific asks.|![placeholder][img-PLACEHOLDER-qb-complete-configure]|
|- First thing to highlight is the general layout of the configurator (Config, Summary, Subtotals)<br><br>- Navigate to the top of the configurator and choose '**Redhat Enterprise Linux**' for your **Operating System** attribute<br><br>- Configuration Rules have now been included that will drive compatibility between the attributes and product selections|**NEW in 262:** the configurator now supports Group and Ramp Segment Scope Rules — transaction scope rules apply correctly to Quote Groups and Ramp Segments. Previously, scope rules failed when groups were present.|![placeholder][img-PLACEHOLDER-configurator-os]|
|- Open the **Tech Specs** tab: **Base Core Count** went from 4 to **8**, and 8 is now the only choice<br><br>- The change shows in the Summary on the right too. No rule message appears|A rule keeps the attributes compatible: with Red Hat, fewer than 8 base cores is no longer on offer.||
|- On the **Software** tab, find **QB API Management Solution** (SKU: **QB-API-MGMT**). It is already selected, and its Purchasing Option is fixed at Term Annual, USD 12,000|This solution is complete with the products, training, and services at termed subscriptions or one time. My customer needs the API Management Solution and we've agreed upon annual terms.|![placeholder][img-PLACEHOLDER-qb-api-purchasing]|
|- Set the quantity of '**QB API Management Solution**' to **5**: from 5 up, the '**Additional API**' product is required. A lower quantity does not trigger the rule||![placeholder][img-PLACEHOLDER-qb-api-additional]|
|- Highlight that the '**Additional API**' product has been selected for you (quantity 1) and that clearing its checkbox has no effect. No rule message appears||![placeholder][img-PLACEHOLDER-qb-api-rule-fired]|
|- Find the **Additional API** product and click the configuration icon (gear) at the end of its row<br><br>- Set **Type** from Flex to **Prod**: its net price goes from USD 9,500 to USD 14,250<br><br>- Click **Save**|My customer needs an additional API as well. I can go a step further and determine the type of API to be quoted, and I can see the price update. Thanks to logic working in the background based off my selections, I can trust that I'm always initially building a technically valid quote.|![placeholder][img-PLACEHOLDER-additional-api-config]|
|- Scroll down to **Services**<br><br>- Deselect **Professional Services Daily Rate**<br><br>- Select **QuantumBit Services Project**<br><br>- Click the configuration icon (gear) at the end of its row|Based on conversations with my customer, I know they're interested in our professional service offerings as well. It's easy for me to add resources at an hourly rate or select from a more predefined scope of work, but for today I'm going to build out a bespoke professional services project for my customer|![placeholder][img-PLACEHOLDER-services-quantum-bit-service-project]|
|- Look through **Engineering Resources**, **Project Management** and **Solution Architecture**: all eight resources are already selected, at quantity 8 (USD 21,600 in all)<br><br>- Change a quantity or clear a resource if you like (Project Manager is required) → **Save**|If I open this project, I can see the predefined resources that are included for me. I can adjust them as needed.|![placeholder][img-PLACEHOLDER-implementation-engineer]|
|- Click **Update Prices**<br><br>* Update Prices does not appear when using Instant Pricing.<br><br>- Click **Save & Exit**<br><br>* Notice the price update in the Quote Summary section: with the choices above the quote has 14 lines and a total of USD 112,350.|Finalizing the configurations I've made and updating pricing, I can trust I've built a technically valid quote.|![placeholder][img-PLACEHOLDER-update-prices-1]|
|- _Skip on a default build: Software Maintenance ships with a fixed price, so this works only after you configure a derived price._<br><br>- In order to show **DERIVED PRICING** be sure to select the '**Software Maintenance**' product in your configuration<br><br>- Including the maintenance product will highlight the ability to price a product off of other factors in the configuration or quote, in this case the '**Software Maintenance**' price will be 20% of the total software included on the quote||![placeholder][img-PLACEHOLDER-software-maintenance-derived]|
|- To show more robust quote line decomposition for **DRO** keep the '**API Access Requests (AEH)**' product in your configuration: the bundle includes it by default.||![placeholder][img-PLACEHOLDER-aeh-product]|
|- Click **Update Prices**<br><br>* Update Prices does not appear when using Instant Pricing.<br><br>- Click **Save & Exit**<br><br>- Close the Product Selection window (if necessary)|Finalizing the configurations I've made and updating pricing, I can trust I've built a technically valid quote.|![placeholder][img-PLACEHOLDER-update-prices-2]|
|- Once configuration is complete, click 'Save & Exit' to return to the quote line screen||![placeholder][img-PLACEHOLDER-config-save-exit]|
|## :solution-in-progress: Product Configuration - QuantumBit Q-Rack 750 Rack Server|||
|From the Quote, click **Browse Catalogs**|My customer is interested in purchasing our state-of-the-art Server (**QB-QRack-750**) for an AI use-case.||
|Navigate to the "**QuantumBit Hardware**" Catalog<br><br>**Server → QuantumBit Q-Rack 750** (third in the list) **→** Click the **Gear Icon** to configure|I have access to an Enterprise Product Catalog that contains multiple catalogs to pick and choose from. Since my customer is interested in purchasing state-of-the-art hardware, we will navigate through our **QuantumBit Hardware Catalog.**<br><br>As a seller, I am able to navigate through the various categories giving me an E-Commerce like product browsing experience.<br><br>Once I've found the appropriate product offering, I will proceed with configuring the solution|![placeholder][img-PLACEHOLDER-qrack-browse]|
|Highlight the **Attribute Categories** (General, Storage, PCIe & Power) & **Component Groups** (Computing, Memory, Storage, PCIe, Power Supply). The server opens at USD 38,687|Our configurator is built on a powerful, constraint-based rules engine. As I select the critical **attributes** and **components** for the customer's solution, the engine automatically filters out all incompatible options. This guarantees we are building a technically valid solution every time.|![placeholder][img-PLACEHOLDER-qrack-attributes]|
|Scroll down & showcase both **Gold & Platinum Processors** available: three Gold, four Platinum|I am able to pick and choose from both Gold & Platinum level processors since I have a General Workload.|![placeholder][img-PLACEHOLDER-qrack-processors]|
|Scroll down & showcase the options of **CPU Cooling** that are available|Similarly, I also have the option to upgrade to a Liquid Cooling system. However, the air cooling for General Workloads is sufficient for this use-case.|![placeholder][img-PLACEHOLDER-qrack-cooling]|
|Scroll up & navigate to the **Workload** attribute → Select **"AI"**|My customer specified that they are interested in an AI Workload. As I update the attribute, the constraint engine has done all of the heavy lifting for me as a seller.|![placeholder][img-PLACEHOLDER-qrack-workload-ai]|
|Highlight how constraints update values dynamically → **Socket Configuration = Dual**, and a **QB-Accel NovaX150** GPU in the Summary<br><br>_Skip the 3D visual on a default build: the build does not install the partner's visualization, so the page shows a photo._|First, as you can see it automatically added a GPU.<br><br>Second, the constraint engine automatically updated the Socket Configuration to Dual, meaning that it must contain two processors.|![placeholder][img-PLACEHOLDER-qrack-3d-gpu]|
|Scroll down to the **Processor Group** → Show that **Gold Level Processors** are **Constrained**: only Platinum is listed, with two of the 8352M selected<br><br>Under **Cooling**, the heat sink is gone and two **QB Liquid Coolers** are selected<br><br>**Save & Exit**: the server adds USD 50,803 to the quote|And just like that, you can see the rules engine at work. Notice two things happened automatically: the processor list is now filtered to show only the compatible Platinum-level options. And second, the quantity has been set to 2, because the system knows this is a Dual Socket Configuration. There's no need to cross-reference a manual or worry about mistakes; the system ensures the configuration is valid.|![placeholder][img-PLACEHOLDER-qrack-processor-constrained]|
|*(rest of the QB Q-Rack 750 click path: Memory, Storage, PCIe, Power Supply. Not written out here. The groups are there on 264, but their options were not walked.)*|||
|## :solution-needed: Product Configuration - QuantumBit Professional Services Project|||
|*(Selling the Services Project on its own is not written out here, and was not walked on 264. Inside the bundle it is the Services step above.)*|||
|## :price-tag: Pricing|||
|- Open the arrow at the end of a quote line: **View**, **Clone**, **Configure**, **Delete**||![placeholder][img-PLACEHOLDER-pricing-explore]|
|- _Skip on a default build (no derived price ships)._<br><br>- Highlight the **DERIVED PRICE** on the '**Software Maintenance**' product||![placeholder][img-PLACEHOLDER-pricing-software-maint-derived]|
|- On the QuantumBit Database line, double-click the cell under **Adjustment Type**, enter **25**, choose **Discount (Percentage)** in the list beside it, click elsewhere, and click '**Save**' (without a type the entry is dropped)<br><br>- On the bundle as added, the total drops from USD 91,000 to USD 88,000 and the **Approval** column shows **Director**<br><br>- To discount the whole quote instead: **Manage Header Adjustment** → Percentage → 10 → **Apply**|After configuring a technically valid solution for my customer, I'm taken to the quote and quote line details where I can adjust my deal. Using RLM, I can add discounts at the individual product level. Prices can also carry more decimals (Setup → **Revenue Settings** → *Decimal Places for Unit Price*, off after a build): up to 6 decimal places for unit-level prices and discount fields on Product Discovery, Quote, and Order pages (default and minimum is 2). Note: only Unit Pricing and Unit Adjustment fields support high scale; final total fields still truncate to 2.|![placeholder][img-PLACEHOLDER-pricing-discount]|
|## :ramps: Ramping & Grouping (NEW in 262: Guided Ramp Schedule with Trials)|||
|**Free Trial Ramp.** Use an empty quote (**Quick Quote** on the account makes one) → **Create Ramp Schedule**.<br><br>- The dialog opens filled in: Annual, 40 months, prorated segment at the end, **Trial Segment** Yes with 30 days at 100% discount<br><br>- The table shows Trial, Year 1, Year 2, Year 3 and Year 4 - Pro-rated; click a cell to change a discount or uplift<br><br>- Click **Create**: the quote shows one group for the schedule with the five segments under it|This shows the **Guided Ramp Schedule with Trial Segments** feature. It replaces slow manual cloning for multi-year ramp deals. It supports free/trial segments + stub periods at start/end.|![placeholder][img-PLACEHOLDER-ramp-trial-segment]|
|*(Adding products to the segments and Manage Usage Resources for Quantum Tokens: not walked on 264.)*|||
|**Continued in the [Asset Lifecycle](#asset-lifecycle) section**|||
|## :document-3870: Document Generation|||
|- Click **Create Proposal** at the top of the quote<br><br>- One dialog holds everything: **Output Document Name** (filled in), **Document Template**, and the attachments|Now I can generate the customer facing document. (The org does not require the approval first.) **NEW in 262:** DocGen now uses the Client-Side LWC for faster preview, Context-DPE Transformations for richer template binding, and Dynamic Watermarks driven by tokens.|![placeholder][img-PLACEHOLDER-docgen-format]|
|- Add files under the attachments if you want them in the document, then click "**Next**"||![placeholder][img-PLACEHOLDER-docgen-attachments]|
|- Allow the document to generate: the PDF preview opens in about half a minute|It was a breeze to generate a document with terms and pricing I outlined in the quote. This document looks fantastic and is completely on brand. I'm going to close out the preview and send to my future customer.|![placeholder][img-PLACEHOLDER-docgen-preview]|
|- Use the download or print icon in the bar of the PDF preview<br><br>- The quote also keeps the file, as PDF and as Word|The quote is ready for customer delivery. I'm also able to download this quote as a PDF or Word file to send to my customer. I can also send it for esignature using Docusign.|![placeholder][img-PLACEHOLDER-docgen-download]|
|## :approval_60-1: Advanced Approvals (Slack Approvals + Preview UX)|||
|- Add discounts of varying amounts to software lines: 15% to under 25% needs the Manager, 25% to under 35% the Director, 35% and up the VP|Continuing as a sales rep, I want to work with my customer on pricing so I can ensure this deal gets done.|![placeholder][img-PLACEHOLDER-approvals-discounts]|
|- Open the **Approvals** tab and notice the **Preview** button on the Approval Workflow card||![placeholder][img-PLACEHOLDER-approvals-preview-ux]|
|- Click **Preview** to see the route: for a 25% discount, Manager and then Director||![placeholder][img-PLACEHOLDER-approvals-preview]|
|- Open the arrow menu at the top right and select **Submit for Approval**, add a comment if you like → **Submit**<br><br>- The quote stays in Draft; refresh the **Approvals** tab to see the request waiting for the Manager group|I can see the discount changes I've made have triggered a need for an approval before I can send this quote off to my customer.|![placeholder][img-PLACEHOLDER-approvals-submit]|
|**Slack Approval Routing.** Switch to the Slack channel set on the approval step (or the reviewer's Slack direct message). Approve directly from the Slack message. **Required setup:** see "Slack Approvals Setup" in Demo Setup section above.<br><br>_Not walked on 264._|This is the **Accelerated Deal Approvals in Slack** feature. Approvers don't need to log into Salesforce to approve — the approval card is delivered to Slack with full context and inline approve/reject.|![placeholder][img-PLACEHOLDER-approvals-slack]|
|- App Launcher → **Approvals**<br><br>- On the home page, select **Review My Approval Work Items**<br><br>_The list is empty until you are in the approver groups: see Approvers in the Demo Setup._|For the in-Salesforce flow: switching hats to an admin/approver role, in the Approvals app I'm able to see a list view of all the requests that need my attention.|![placeholder][img-PLACEHOLDER-approvals-pending]|
|- Navigate to the down arrow on the line of the approval request<br>- Select **Review**<br><br>_Or decide on the quote itself: **Approvals** tab → **Work Guide** → **Approve** or **Reject** → **Finish**._||![placeholder][img-PLACEHOLDER-approvals-review]|
|- Select **Approve the work item** or **Reject the work item** → **Confirm** → refresh the list: after the Manager approves, the Director's request is there<br><br>- After the Director rejects, submit the quote again: Smart Approval approves the Manager level by itself, because the discount is still in the range that level approved, and only the Director decides again<br><br>_The quote stays in Draft after either decision._||![placeholder][img-PLACEHOLDER-approvals-decision]|
|- Go back to the **Home** tab in the **Approvals** app<br><br>- Select **Manage My Approval Submissions**<br><br>- Highlight the **status** of your approval request: Approved or Rejected once it is decided|Now switching back to the sales rep view, with the new revenue cloud I'm able to review everything I've submitted for approval and what status it is in.|![placeholder][img-PLACEHOLDER-approvals-status]|
|## :agentforce: AgentForce Quoting Agent (Enhanced in 262): skip on a default build|||
|Ensure you've gone through the setup steps<br><br>Open the Einstein Window, pin it, and select the *Revenue Quote Management* agent<br><br>**Note:** fresh builds don't publish this agent for now because of a platform defect; skip this whole AgentForce Quoting Agent section until it is restored.||![placeholder][img-PLACEHOLDER-agent-pin]|
|The Revenue Cloud AgentForce Quoting Agent is designed to be used on the Opportunity of any Account in Salesforce.<br><br>Use a prompt like:<br>'Create a new business quote on this opportunity, starting today for 12 months. Add 1 of the QuantumBit Complete Solution'<br>OR<br>'Create a new business quote on this opportunity, starting today for 12 months. Add 5 of the QuantumBit Subscription at a 25% discount and 1 of the QuantumBit Database.'||![placeholder][img-PLACEHOLDER-agent-prompt]|
|Einstein will now automate the creation of the quote and add the appropriate products. Navigate to the quote that was created from the agent's links or by refreshing the opportunity.|||
|If you would like, apply a discount via the agent: 'On the [insert quote name] quote, apply a 15% discount to the QuantumBit Subscription and summarize and open the quote.'|||
|Once you are happy with your quote click **Create Proposal** at the top of the quote. Review the Document.|||
|Use the prompt 'summarize this quote' for a quote summary.||![placeholder][img-PLACEHOLDER-agent-summarize]|
|Continue with 'draft an email using this summary' for the email draft.||![placeholder][img-PLACEHOLDER-agent-email]|

---

## Order Entry, Fulfillment, & DRO

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-dro-hero]
:::
:::

> **What's new in 262:** DRO Templates (Beta), DRO & OMS Interop (Beta), Future-Dated and Backdated Amendments and Renewals support (needs time-awareness, which a build leaves off: see [Time-aware fulfillment](../../guides/known-limitations-264.md#time-aware-fulfillment)).

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|- When ready, click '**Create Order**', choose '**Create Single Order**', and click '**Finish**' (Redirect to Order is on by default, so the new order opens).<br><br>_This works on a quote in Draft, even while its approval is pending._||![placeholder][img-PLACEHOLDER-dro-create-order]|
|- Look at the order page: tabs **Lines**, **Details**, **Billing Arrangement**, **Schedules**, **All Invoices**, **Fulfillment**, **Related**|Now from the perspective of Beth in Sales Ops, all the information created in the quote is available automatically in the Order details.|![placeholder][img-PLACEHOLDER-dro-order-detail]|
|- Evaluate the order items on the **Lines** tab|From within the order, I see all the items that were quoted previously, now order items.|![placeholder][img-PLACEHOLDER-dro-order-items]|
|*The Bill To Contact comes from the account; check it in **Details** before you activate.*<br><br>- Click **Activate** → **Activate**<br><br>- The build does not create a contract at this point: the flow for it ships switched off. To show one, use **New Contract** in the arrow menu|I'll activate this order. That creates the customer's assets and the billing schedules, and starts fulfillment.|![placeholder][img-PLACEHOLDER-dro-activate]|
|App Launcher → **Dynamic Revenue Orchestrator**. The home page lists active fulfillment plans, failed steps and today's tasks.<br><br>Use the order you just activated: decomposition and the plan exist only after activation. For a richer story, prepare and activate an order with the QB complete solution ramped over two years (_not walked on 264_).<br><br>**Year 1:** QB-COMPLETE Qty 1, QB Services Project Qty 1, Additional API Qty 10, AEH Qty 100<br>**Year 2:** QB-COMPLETE Qty 1, QB Services Project Qty 1, Additional API Qty 15, AEH Qty 125|As a SalesOps manager, I start my day in the Dynamic Revenue Orchestrator home page.|![placeholder][img-PLACEHOLDER-dro-home]|
|Open the navigation menu → **Orders** → your activated order|I can see the order that needs my review.|![placeholder][img-PLACEHOLDER-dro-draft-order]|
|Showcase the "Lines" tab on the order to talk through the breakdown of this order|These are the products as they were sold.|![placeholder][img-PLACEHOLDER-dro-lines]|
|Open the **Fulfillment** tab: order products on the left, decomposed lines on the right (5 and 6 for the bundle as added). Before activation the tab is empty|My order provisioning process doesn't have to stop here.|![placeholder][img-PLACEHOLDER-dro-decomposition]|
|Click the link icon on a line to see what it belongs to: **Finance Service**, for example, covers four order products|||
|Click **View Orchestration Plan** on the bar in the same tab|Another awesome feature is the **Orchestration Plan**, where I can see at a glance which steps are done and which are waiting.|![placeholder][img-PLACEHOLDER-dro-orch-plan]|
|Point out the lanes per product, the step cards (green Completed, blue In Progress, Pending) and the clock icon on a step that waits for a person. The plan of the bundle as added has 10 steps|||
|_Skip on a default build: the org has no Order Analytics Dashboard. It comes with Revenue Management Intelligence, which the build does not set up._|This order is just one of many. For my orders across the board, I rely on our OOTB Order Analytics Dashboard, powered by Revenue Management Intelligence.|![placeholder][img-PLACEHOLDER-dro-analytics-dashboard]|
|_Skip on a default build: it is part of the same dashboard._|Instead of digging through multiple systems, I can see the exact source statuses of where my orders are sitting.|![placeholder][img-PLACEHOLDER-dro-staging-report]|
|**Orchestration template (optional).** Setup → **Salesforce Go** → Revenue Cloud → Data Packs → **High Tech Order Orchestration Template**. Installing it cannot be undone, so use an org you can throw away.<br><br>_Seen in Salesforce Go; not installed in the 264 walk._|A ready-made orchestration template saves authoring the plan from scratch for a common order type.|![placeholder][img-PLACEHOLDER-dro-templates]|
|_Skip on a default build: the build does not set up DRO & OMS Interop (Beta)._|With the interop set up, an order's status stays in step between DRO and Order Management.|![placeholder][img-PLACEHOLDER-dro-oms-interop]|
|Close out|With Dynamic Revenue Orchestration, my daily manual tasks have become much more automated.||

---

## Asset Lifecycle

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-asset-hero]
:::
:::

> **What's new in 262:** Early Renewal for Ramped Asset (renew a ramped asset ahead of schedule with new ramp segments replacing remainder).

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|Revenue Cloud app → **Infinitech** → **Assets** tab. **Managed Assets** lists what the activated order created|The customer's assets come straight from the order.||
|**Amend.** Select the QuantumBit Complete Solution asset → **Amend** → keep today's date → **Submit**. An amendment quote opens with the 5 lines at quantity 0 and a total of 0. Enter the change in quantity on a line, then **Create Order**<br><br>_Walked up to the amendment quote._|I only quote the difference; what the customer already has stays as it is.||
|**Renew.** Select the asset → **Renew** → **Automatic Renewal** → **Submit**<br><br>_The dialog was opened on 264 but not submitted._<br><br>Renew an asset once: the list doesn't say that it already has a renewal, and can make a second quote.|A renewal quote starts where the current term ends.||
|**Early Renewal for Ramped Asset.** Select the ramped asset → **Renew** → **Override Renewal Term** → set **Renewal Term Start Date** (End Date is optional), and select **Create a ramp schedule** if the new term should ramp → **Submit**. The dialog says that the unused part of the current term is refunded by a quote or order.<br><br>_The dialog was opened on 264 but not submitted, and not on a ramped asset._|This is the **Early Renewal for Ramped Asset** feature. Use cases: (a) end a 3-year ramp after 2 years for a renegotiated 2-year contract, (b) consolidate ramped + non-ramped assets in a single renewal quote.|![placeholder][img-PLACEHOLDER-asset-early-renewal]|

---

## Invoicing & Billing

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-invoice-hero]
:::
:::

> **What's new in 262 (RCB headlines):** Upgraded Invoice Batch Run · Streaming Invoice Processing · Billing Settlements Central · Advanced Amendments · Amendments with Milestone Billing · Refund Orchestration.

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|App Launcher :app-launcher-81: → **Billing**. The home page is the **Billing Operations Console**: invoices, draft invoices, batch runs, credit memos, failed invoices and error logs|Revenue Cloud is a cross-functional operating layer. The product catalog, pricing rules, and billing logic all live on the single unified data model — sales can quote with confidence, Finance can reconcile and forecast in real time, and RevOps gains the telemetry to iterate on pricing and packaging every sprint.||
|Revenue Cloud app → account → **Billing** tab: invoices, payments, and **Settlements & Adjustments**|As a billing operations persona I have all the information I need on the billing app what we call billing 360.|![placeholder][img-PLACEHOLDER-billing-360]|
|Revenue Cloud app → the quote with the bundle|Revenue Cloud Billing is designed to work seamlessly with our CPQ engine upstream without the need for extensive integration.||
|Open the order you activated → **Schedules** tab. If you activated with this tab open, go to another tab and back: the list does not change while you stay on it. The bundle as added gives 8 billing schedules. The list shows this order's billing schedule groups; the ones that have ended show when you click **Total** (an org built before the fix of 2026-12-28 lists those of the whole account, and needs a reload of the page after activation)|Once the quote is converted to the order. Upon order activation, Revenue Cloud Billing immediately generates an accurate record of my billable products in the Billing Schedules object. **NEW in 262:** Streaming Invoice Processing handles invoice generation as a near-real-time stream rather than batch waits.|![placeholder][img-PLACEHOLDER-billing-schedules]|
|On demand: order → arrow menu → **Generate Invoices** → keep the dates and **Draft** → **Generate**. The draft appears within a minute on **All Invoices** after you reload the page (on an org built before the fix of 2026-12-27 that tab stays empty: use the account's **Billing** tab), due in 30 days: for the bundle as added with the 25% QuantumBit Database discount, USD 88,000 plus 10% tax, USD 96,800. Open it and click **Post Draft Invoice**<br><br>Automated: Billing app → Home → **Next Invoice Run** → **New Schedule** (_not walked on 264_)|Automate invoice generation by leveraging the scheduler. **NEW in 262:** the Upgraded Invoice Batch Run improves throughput and observability for large batch runs.|![placeholder][img-PLACEHOLDER-invoice-scheduler]|
|Billing app → open the invoice: **Invoice Lines**, **Line Summary**, **Journal Entries**, and Invoice Health on the right<br><br>Click **Generate Invoice Document**: the PDF opens in seconds and is kept on the invoice|In addition to generating the invoice data, we can also generate the invoice document and send it via email to your end customer.||
|**Settlements.** Revenue Cloud app → account → **Billing** tab → **Settlements & Adjustments**: invoices, payments, credit memos and debit memos, with **Apply Credits** and **Apply Payments**<br><br>_The Billing app has a **Billing Central Dashboard** item, but on a default build it opens on "No apps yet". For Billing Settlements Central, the Help says an admin adds it through App Manager._|Everything open on this account, and what can settle it, is in one place.|![placeholder][img-PLACEHOLDER-billing-settlements-central]|
|**Advanced Amendments + Amendments with Milestone Billing.** Open an active subscription. Initiate Amendment. Notice the new Advanced Amendment flow with milestone-billing alignment.<br><br>_Not walked on 264._|This shows the **Advanced Amendments** + **Amendments with Milestone Billing** features. They cover complex amendment scenarios that used to need manual workarounds.|![placeholder][img-PLACEHOLDER-billing-amendments]|
|Revenue Cloud app → posted invoice: **Apply Payment**, or the **Merchant-Submitted Payment** component on the right (needs a merchant account)<br><br>_The page was seen; no payment was taken on 264._|RCB supports various payment methods like CC, ACH with payment gateways like Stripe, Adyen.|![placeholder][img-PLACEHOLDER-payment-scheduler]|
|Write off the invoice with the command in [Write off an invoice](../../guides/quote-to-cash-runbook.md#write-off-an-invoice), then refresh the invoice. A build puts no Write Off button on the invoice page<br><br>_The command was not run in this walk._|In the event the balance is uncollectable, you have the option to write off the invoice balance.||
|**Refund Orchestration.** From a paid invoice, initiate a Refund. Show the new orchestration flow that handles partial / full refunds with downstream system propagation.<br><br>_Not walked on 264._|This is the **Refund Orchestration** feature: refund processing includes orchestration for downstream propagation.|![placeholder][img-PLACEHOLDER-billing-refund-orchestration]|
|Show collection plans and payment promises: see [Payments & Collections](#payments--collections)|||
|Transaction journal → GL Account period summary<br><br>_Not walked on 264._|Revenue cloud billing optionally can be configured to act as an AR subledger.||
|_Skip on a default build: the billing portal is off (`billing_portal`)._ Account → Contact → log in as the portal user|With our Billing Portal built on Experience cloud you are able to expose the billing portal to your end users.||
|Salesforce lightning → Go to invoice → Invoice line with usage → Initiate the billing agent<br><br>_The build has the Billing Assistant; the conversation was not walked on 264._|Revenue cloud which is built on core now can take advantage of Agentic AI capabilities.||
|_Skip on a default build: Revenue Management Intelligence is not set up, so there is no billing dashboard._|Running your business, numbers/KPIs are important to gauge how your billing operations are running. With Tabnext and RMI we are able to expose the key KPIs metrics your organization cares about.||

---

## Payments & Collections

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-payments-hero]
:::
:::

> **What's new in 262:** Collections Agent · OOB Dunning Template.

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|App Launcher :app-launcher-81: → **Billing - Collections**. The home page lists the collection plans; the navigation menu has the **Collections Specialist Console** and the **Collections Dashboard**|||
|Revenue Cloud app → posted invoice: **Apply Payment**, or the **Merchant-Submitted Payment** component on the right (needs a merchant account)<br><br>_The page was seen; no payment was taken on 264._|RCB supports various payment methods like CC, ACH with payment gateways like Stripe, Adyen.||
|Write off the invoice with the command in [Write off an invoice](../../guides/quote-to-cash-runbook.md#write-off-an-invoice), then refresh the invoice. A build puts no Write Off button on the invoice page<br><br>_The command was not run in this walk._|In the event the balance is uncollectable, you have the option to write off the invoice balance.||
|Show collection plans and payment promises. The list is empty after a build: a plan needs an overdue invoice<br><br>_Not walked on 264._|RCB has full collection and dunning capabilities. As a collection agent or collection manager I can take a look at my assigned collection plans.||
|**Collections Agent.** Initiate the Collections Agent on an overdue invoice. Use a prompt like 'draft a dunning email for this invoice and schedule a follow-up call'. Show the generated dunning artifact.<br><br>_Not walked on 264._|This is the **Collections Agent** feature: an Agentforce-powered collections workflow that drafts dunning communications and schedules follow-ups.|![placeholder][img-PLACEHOLDER-collections-agent]|
|**Dunning template (optional).** Setup → **Salesforce Go** → Revenue Cloud → Data Packs → **Dunning Orchestration Solution**. Installing it cannot be undone, so use an org you can throw away.<br><br>_Seen in Salesforce Go; not installed in the 264 walk._|A ready-made dunning solution saves authoring the communication from scratch.|![placeholder][img-PLACEHOLDER-collections-dunning-template]|

---

## Usage Management & Rating

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-usage-hero]
:::
:::

> **What's new in 262:** Usage Product Guided Setup (enhanced) · Usage Product Activation API · Consumption Agent (continues from 260).

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|Revenue Cloud app → account → **Usage** tab → **Add Usage**, then **Process Usage**. The steps are in the Usage Management Tool part of the Demo Setup; worked scenarios are in [the consumption demo guide](../../guides/qb-consumption-demo-scenarios.md)<br><br>_Process Usage was walked on 264; loading usage and View Usage were not._|||
|**Usage Product Guided Setup.** Setup has no page for it. See the Help article "Configure a Usage-Based Product with Guided Workflow"<br><br>_Not walked on 264._|This is the **Usage Product Guided Setup** enhancement: a guided wizard in place of a manual setup in many steps.|![placeholder][img-PLACEHOLDER-usage-guided-setup]|

---

## Revenue Management Intelligence

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-rmi-hero]
:::
:::

> **Skip on a default build:** the build does not set up Revenue Management Intelligence. The only standard report dashboards in the org are the partner ones.

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|*(No click path: set up Revenue Management Intelligence first.)*|||

---

## Salesforce Contracts (NEW Capabilities in 262)

::: {.layout}
::: {.column}
![placeholder][img-PLACEHOLDER-contracts-hero]
:::
:::

> **What's new in 262:** AI-Supported Bulk Contract Extraction · Advanced Approvals for Contracts · Contract metadata extraction from legacy PDFs.

|**Click Path/Action**|**Talk Track**|**Screenshot**|
|  ---  |  ---  |  ---  |
|App Launcher → **Salesforce Contracts** (navigation: Contracts, Document Clause Sets, Document Clauses)|||
|**AI-Supported Bulk Contract Extraction.** Navigate to Contracts → Bulk Import → Upload Legacy Contract PDFs. Show the extraction job pulling metadata (parties, terms, renewal dates, line items) from a batch of PDFs.<br><br>_Not walked on 264._|This is the **AI-Supported Bulk Contract Extraction** feature: protect margins and unlock historical data trapped in legacy contract PDFs. Particularly valuable for renewals where pre-Salesforce contracts need to be visible alongside current ones.|![placeholder][img-PLACEHOLDER-contracts-bulk-extraction]|
|**Advanced Approvals for Contracts.** From a contract record, initiate Advanced Approvals. Walk through the multi-stakeholder serial workflow (Legal → Finance → CRO).<br><br>_Not walked on 264._|This is the **Advanced Approvals for Contracts** feature: multi-stakeholder serial approval workflows on Contracts (now leveraging the unified Approvals framework).|![placeholder][img-PLACEHOLDER-contracts-advanced-approvals]|

---

## Image Marker Reference

> All `[img-PLACEHOLDER-*]` markers are placeholder slugs. Real Slack file IDs are substituted at canvas-publish time. SME pass required to capture screenshots against a 264 demo org.

```
img-PLACEHOLDER-quantumbit-hero
img-PLACEHOLDER-demo-setup-hero
img-PLACEHOLDER-build-catalog-index
img-PLACEHOLDER-refresh-decision-tables
img-PLACEHOLDER-approval-emails
img-PLACEHOLDER-billing-portal-1
img-PLACEHOLDER-billing-portal-2
img-PLACEHOLDER-rc-agents
img-PLACEHOLDER-slack-approvals-setup
img-PLACEHOLDER-product-discovery-constraints
img-PLACEHOLDER-tools-hero
img-PLACEHOLDER-account-utilities
img-PLACEHOLDER-usage-management-tool
img-PLACEHOLDER-create-ramp-schedule
img-PLACEHOLDER-quick-quote
img-PLACEHOLDER-bugs-hero
img-PLACEHOLDER-personas-hero
img-PLACEHOLDER-persona-edgar
img-PLACEHOLDER-persona-kristen
img-PLACEHOLDER-persona-anne
img-PLACEHOLDER-persona-shaun
img-PLACEHOLDER-persona-beth
img-PLACEHOLDER-persona-jeane-claude
img-PLACEHOLDER-opp-to-order-hero
img-PLACEHOLDER-account-infinitech
img-PLACEHOLDER-create-opportunity
img-PLACEHOLDER-new-quote
img-PLACEHOLDER-save-quote
img-PLACEHOLDER-browse-catalog
img-PLACEHOLDER-select-catalog
img-PLACEHOLDER-software-catalog
img-PLACEHOLDER-qb-complete-add
img-PLACEHOLDER-qb-complete-configure
img-PLACEHOLDER-configurator-os
img-PLACEHOLDER-qb-api-purchasing
img-PLACEHOLDER-qb-api-additional
img-PLACEHOLDER-qb-api-rule-fired
img-PLACEHOLDER-additional-api-config
img-PLACEHOLDER-services-quantum-bit-service-project
img-PLACEHOLDER-implementation-engineer
img-PLACEHOLDER-update-prices-1
img-PLACEHOLDER-software-maintenance-derived
img-PLACEHOLDER-aeh-product
img-PLACEHOLDER-update-prices-2
img-PLACEHOLDER-config-save-exit
img-PLACEHOLDER-qrack-browse
img-PLACEHOLDER-qrack-attributes
img-PLACEHOLDER-qrack-processors
img-PLACEHOLDER-qrack-cooling
img-PLACEHOLDER-qrack-workload-ai
img-PLACEHOLDER-qrack-3d-gpu
img-PLACEHOLDER-qrack-processor-constrained
img-PLACEHOLDER-pricing-explore
img-PLACEHOLDER-pricing-software-maint-derived
img-PLACEHOLDER-pricing-discount
img-PLACEHOLDER-ramp-trial-segment
img-PLACEHOLDER-docgen-format
img-PLACEHOLDER-docgen-attachments
img-PLACEHOLDER-docgen-preview
img-PLACEHOLDER-docgen-download
img-PLACEHOLDER-approvals-discounts
img-PLACEHOLDER-approvals-preview-ux
img-PLACEHOLDER-approvals-preview
img-PLACEHOLDER-approvals-submit
img-PLACEHOLDER-approvals-slack
img-PLACEHOLDER-approvals-pending
img-PLACEHOLDER-approvals-review
img-PLACEHOLDER-approvals-decision
img-PLACEHOLDER-approvals-status
img-PLACEHOLDER-agent-pin
img-PLACEHOLDER-agent-prompt
img-PLACEHOLDER-agent-summarize
img-PLACEHOLDER-agent-email
img-PLACEHOLDER-dro-hero
img-PLACEHOLDER-dro-create-order
img-PLACEHOLDER-dro-order-detail
img-PLACEHOLDER-dro-order-items
img-PLACEHOLDER-dro-activate
img-PLACEHOLDER-dro-home
img-PLACEHOLDER-dro-draft-order
img-PLACEHOLDER-dro-lines
img-PLACEHOLDER-dro-decomposition
img-PLACEHOLDER-dro-orch-plan
img-PLACEHOLDER-dro-analytics-dashboard
img-PLACEHOLDER-dro-staging-report
img-PLACEHOLDER-dro-templates
img-PLACEHOLDER-dro-oms-interop
img-PLACEHOLDER-asset-hero
img-PLACEHOLDER-asset-early-renewal
img-PLACEHOLDER-invoice-hero
img-PLACEHOLDER-billing-360
img-PLACEHOLDER-billing-schedules
img-PLACEHOLDER-invoice-scheduler
img-PLACEHOLDER-billing-settlements-central
img-PLACEHOLDER-billing-amendments
img-PLACEHOLDER-payment-scheduler
img-PLACEHOLDER-billing-refund-orchestration
img-PLACEHOLDER-payments-hero
img-PLACEHOLDER-collections-agent
img-PLACEHOLDER-collections-dunning-template
img-PLACEHOLDER-usage-hero
img-PLACEHOLDER-usage-guided-setup
img-PLACEHOLDER-rmi-hero
img-PLACEHOLDER-contracts-hero
img-PLACEHOLDER-contracts-bulk-extraction
img-PLACEHOLDER-contracts-advanced-approvals
```

---

## Generation Notes

**Source canvas:** prior-release Slack canvas (260 / Spring '26 / v66.0), used as the structural template; saved verbatim in a private maintainer notes repo (650 lines).

**262 deltas applied:**
- Updated release identifier in title and "How do I get my own copy" section (264 TFID placeholder pending; see the TFID line above)
- Added "What's New in 262" highlights section (RCA + RCB)
- Added Slack Approvals Setup + Product Discovery Constraint Rules to Demo Setup
- Annotated Ramp Schedule section with GA-status update (was preview in 260)
- Updated Pricing section with Decimal Currency Value Scale (262 GA)
- Added "Slack Approval Routing" sub-section under Advanced Approvals
- Annotated Configurator section with Group/Ramp Segment Scope Rules (262 GA)
- Annotated DocGen section with Client-Side LWC, Context-DPE, Dynamic Watermarks
- Added DRO Templates + DRO & OMS Interop sub-sections
- Added Early Renewal for Ramped Asset to Asset Lifecycle
- Added Streaming Invoice Processing, Upgraded Invoice Batch Run, Billing Settlements Central, Advanced Amendments, Amendments with Milestone Billing, Refund Orchestration to Invoicing & Billing
- Added Collections Agent + OOB Dunning Template to Payments & Collections
- Added Usage Product Guided Setup to Usage Management
- Added AI-Supported Bulk Contract Extraction + Advanced Approvals for Contracts to Salesforce Contracts (which expanded materially in 262)
- Annotated personas with 262-specific use cases (Shaun → Early Renewal; Beth → DRO/OMS Interop; Jeane Claude → Streaming/Batch/Refund)

**264 walk (2026-12-27):** every section above was walked on a default build except the billing portal setup, the rows marked "Not walked on 264" or "Skip on a default build", and the rows whose note says how far the walk went.

**Still needs an SME pass before publishing:**
- TFID identifier (pending 264 publication; the 262 placeholder is retired)
- DOT files Drive folder URL (pending 264 deploy)
- Setup UI screenshots, captured against a live 264 org
- Known Bugs list (new items from the 264 release notes)
- Slack Approvals: the steps follow the 264 Help articles; no Slack workspace was connected
- The rows marked "Not walked on 264" or walked only in part, above all payments and refunds, write-off, collections, usage, and the contract features
- The click paths that are not written out here: the rest of the Q-Rack 750, the Services Project on its own, and usage

**Image substitution:** All `[img-PLACEHOLDER-*]` markers must be replaced with real Slack file IDs at canvas-publish time. Recommended: capture screenshots against a 264 demo org built with the build harness (`python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs`; the org lasts one day unless you raise `days`, see `docs/guides/build-harness.md`) with full feature flags, upload via Slack file upload API, substitute the markers via search-replace.

**Skill that produced this:** `skills/qb-demo-script/SKILL.md` (Foundations, generation mode = `regenerate`).

**Manifest entry:** This artifact lives at `docs/enablement/264/qb-demo-script.md` and is registered in `.claude/skill-manifest.yml` under `foundations.skills.qb-demo-script` (skill) producing output at `foundations.grounding.qb_demo_script_264` (artifact).
