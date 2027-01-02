# Dynamic UX Assembly

> Implemented in: `scripts/ux/` (CCI-free: assembler, retrieve, diff, writeback,
> deploy; CLI `scripts/ux/ux_tool.py`, see `scripts/ux/README.md`)
> Shared utilities: `scripts/ux/_flags.py` (feature flags, standalone order, source resolver)
> CCI: task `assemble_and_deploy_ux` (thin wrapper, `tasks/rlm_ux_assembly.py`), flow `prepare_ux`
> Template root: `templates/`
> Output: `unpackaged/post_ux/` (git-tracked)

---

## Overview

Dynamic UX Assembly replaces the previous approach of maintaining duplicate, hand-edited
UX metadata files scattered across every `unpackaged/post_*` feature directory. Instead, a
single late-stage CCI task (`assemble_and_deploy_ux`) builds the correct version of every
UX artifact from composable templates and feature-flag-driven logic, then deploys them all
in one `sf project deploy start` call at **step 31** of `prepare_rlm_org` (followed by
`prepare_scratch` at step 32 and `refresh_all_decision_tables` at step 33).

### Problems it solves

| Before | After |
|--------|-------|
| 19+ copies of `RLM_Quote_Record_Page.flexipage-meta.xml` across `post_*` directories, each needing manual sync | One base template + per-feature YAML patch files; assembly is automatic |
| Layouts deployed at step 5 via `deploy_full`, causing Admin profile failures on fresh orgs | Layouts, compact layouts, and list views deployed at step 31 after all objects exist |
| `Admin.profile-meta.xml` deploying stale layout assignments every time `deploy_full` ran | Profile stripped to class-accesses-only at step 5; full profile assembled at step 31 |
| No gate — UX always deployed even during isolated feature testing | `ux: true` feature flag in `cumulusci.yml`; set `ux: false` to bypass entirely |
| Compact layouts and list views in feature `unpackaged/post_*` dirs, not conditionally assembled | Moved to `templates/objects/`; assembled with feature-conditional copy order |

---

## Feature Flag

```yaml
# cumulusci.yml → project.custom
ux: true   # Set false to skip prepare_ux entirely (useful for isolated feature testing)
```

`prepare_ux` does no work unless `ux=true`. The guard lives on each step *inside*
`prepare_ux`, not on the `prepare_rlm_org` step that calls it — CumulusCI reads `when:`
only for `task:` steps and discards it on a `flow:` step:

```yaml
# prepare_ux
steps:
  1:
    task: assemble_and_deploy_ux
    when: project_config.project__custom__ux
  2:
    task: reorder_app_launcher
    when: project_config.project__custom__ux
```

To skip UX during testing, set `ux: false` under `project: custom:` in `cumulusci.yml`, or build with a
harness scenario whose `flag_overrides` turn it off (`ent-lightweight`).

---

## Template Directory Layout

```
templates/
├── flexipages/
│   ├── base/                           # 28 base flexipages (most moved from force-app/main/default/flexipages/)
│   │   ├── RLM_Quote_Record_Page.flexipage-meta.xml
│   │   └── ... (27 others)
│   ├── standalone/                     # Feature-specific pages (new pages or non-additive overrides)
│   │   ├── billing/                    # 17 billing pages (billing schedules, invoice, usage policies, utility bar)
│   │   ├── billing_ui/                 # 9 pages for the custom billing console (billing_ui=true; the Collections Dashboard page ships in unpackaged/post_billing_ui with its tab)
│   │   ├── collections/                # 3 collections pages
│   │   ├── constraints/                # RLM_Asset_Action_Source_Record_Page
│   │   ├── mfg_core/                   # RLM_MFG_Sales_Agreement_Record_Page
│   │   ├── payments/                   # 2 payments pages (payment, and an invoice page that the billing tier's replaces)
│   │   └── prm_pricing/                # 2 Channel Program record pages
│   └── patches/                        # YAML patch files for additive/positional changes
│       ├── approvals/                  # RLM_Quote_Record_Page
│       ├── asset_lifecycle_actions/    # Asset, Opportunity and Quote record pages
│       ├── billing/                    # RLM_Account_Record_Page, RLM_Billing_Account_Record_Page
│       ├── billing_ui/                 # 3 pages (billing account, collections account, order)
│       ├── billing_core/               # 3 pages (account, billing schedule group, collections account): the platform's billing
│       │                               #   components, when billing=true and billing_ui=false
│       ├── constraints/                # RLM_Product_Record_Page
│       ├── docgen/                     # RLM_Quote_Record_Page
│       ├── guidedselling/              # RLM_Product_Record_Page
│       ├── large_stx/                  # Order and Quote record pages
│       ├── large_stx_utils/            # RLM_Account_Record_Page, utils=true (after the QuickQuote action)
│       ├── large_stx_no_utils/         # RLM_Account_Record_Page, utils=false
│       ├── mfg_core/                   # Account, Contract, Order and Quote record pages
│       ├── mfg_core_clm/               # RLM_Contract_Record_Page, clm=true as well
│       ├── mfg_rebates/                # Quote and Sales Agreement record pages (the rebates card)
│       ├── payments/                   # RLM_Account_Record_Page (the Billing tab's Payments sub-tab)
│       ├── personas/                   # RLM_Quote_Record_Page
│       ├── prm_pricing/                # Account and Quote record pages
│       ├── qbrix/                      # RLM_Asset_Record_Page (takes four standard actions off)
│       ├── quantumbit/                 # RLM_Home_Page_Default
│       ├── tso/                        # RLM_Billing_Home_Page, RLM_Collections_Account_Record_Page
│       └── utils/                      # 5 pages: Account, Asset, Opportunity and Quote record pages, Home page
├── layouts/
│   ├── base/                           # 18 base layouts (moved from force-app/main/default/layouts/)
│   ├── billing/                        # 3 billing-specific layouts
│   ├── constraints/                    # 2 constraints overrides (OrderItem, QuoteLineItem)
│   └── mfg_core/                       # ServiceContract-RLM_MFG_Service_Contract_Layout
├── applications/
│   ├── base/                           # RLM_Revenue_Cloud.app-meta.xml (core/minimal)
│   ├── quantumbit/                     # RLM_Revenue_Cloud QB variant (selected when quantumbit=true)
│   ├── tso/                            # RLM_Revenue_Cloud TSO variant (selected when tso=true)
│   ├── patches/                        # RLM_Revenue_Cloud actionOverrides: billing, payments, rates, prm_pricing;
│   │                                   #   RLM_Revenue_Cloud header color: badger; Sales Agreements tab and page: mfg_core;
│   │                                   #   Advanced Forecasts tab: mfg_aaf;
│   │                                   #   billing_ui/standard__CollectionConsole: Collections Dashboard tab (conditional-app nav patch)
│   └── conditional/
│       ├── billing/                    # standard__BillingConsole (billing=true)
│       ├── billing_ui/                 # standard__BillingConsole variant (billing_ui=true)
│       ├── collections/                # CollectionConsole + Receivables Management (conditional)
│       └── mfg_rebates/                # RLM_MFG_Rebates (mfg_core=true and mfg_rebates=true)
├── objects/
│   ├── base/                           # Object UX bindings, compact layouts and list views from force-app
│   │   ├── Asset/, Contract/, Order/, OrderItem/, Quote/, QuoteLineItem/,
│   │   │   FulfillmentOrderLineItem/   # <Object>.object-meta.xml (actionOverrides, compactLayoutAssignment)
│   │   ├── Asset/compactLayouts/, Contract/compactLayouts/, Quote/compactLayouts/
│   │   └── Account/, Asset/, Contact/, Contract/, Order/, Product2/ listViews/
│   ├── billing/                        # Billing-specific (active when billing=true)
│   │   ├── Account/compactLayouts/RLM_Billing_Account_Compact_Layout.compactLayout-meta.xml
│   │   ├── BillingScheduleGroup/listViews/RLM_All_Billing_Schedule_Groups.listView-meta.xml
│   │   ├── Invoice/listViews/RLM_Failed_Invoices.listView-meta.xml
│   │   └── TransactionJournal/ (compact layout + object UX bindings)
│   └── collections/                    # Collections (active when collections=true)
│       └── CollectionPlan/listViews/RLM_All_Collection_Plans.listView-meta.xml
└── profiles/
    ├── base/                           # Full canonical profiles with all layout assignments
    │   ├── Admin.profile-meta.xml
    │   ├── RLM Custom Partner Community User.profile-meta.xml
    │   └── RLM Sales Representative.profile-meta.xml
    └── patches/
        ├── billing/Admin.yml           # Adds billing layout assignments and tabs (billing=true)
        ├── collections/Admin.yml       # Opens the Receivables Management app to administrators (collections=true)
        ├── constraints/Admin.yml       # No-op (layout content changes, names unchanged)
        ├── mfg_core/                   # Admin and RLM Sales Representative: the service contract layout (mfg_core=true)
        ├── mfg_rebates/Admin.yml       # Opens the Rebates app to administrators (mfg_core=true and mfg_rebates=true)
        └── prm/
            └── RLM Custom Partner Community User.yml   # Adds PRM layout assignments (prm=true)
```

There is no `templates/flexipages/standalone/tso/`. The `tso` tier exists in the
standalone order (`_STANDALONE_ORDER`) but no directory backs it, so it contributes
nothing; the `utils` tier is in the order too (gated on `utils`) with no
directory. TSO flexipage behavior is the two patches in `patches/tso/` plus the TSO
application template.

---

## Metadata Types and Assembly Logic

### Flexipages

**Source resolution** (last write wins):
1. Base pages from `templates/flexipages/base/`
2. Feature standalone overrides applied in deploy order:
   `payments → billing → billing_ui → tso → constraints → utils → docgen → approvals → collections → prm_pricing → mfg_core`
   (only tiers whose directory exists under `templates/flexipages/standalone/` contribute: today `payments`, `billing`, `billing_ui`, `constraints`, `collections`, `prm_pricing`, `mfg_core`)
   *(Canonical order defined in `scripts/ux/_flags._STANDALONE_ORDER`; assembly, retrieve, diff and writeback all use this shared constant)*

**Patch application** (additive, in deploy order):
`quantumbit → utils → asset_lifecycle_actions → guidedselling → billing → billing_ui → billing_core → payments → approvals → docgen → tso → constraints → large_stx → large_stx_utils → large_stx_no_utils → collections → personas → prm_pricing → mfg_core → mfg_core_clm → mfg_rebates → qbrix`
*(Canonical order defined in `scripts/ux/_flags.FLEXIPAGE_PATCH_ORDER`)*

`billing_core` is the alternative to `billing_ui`, not an addition: its gate is `billing` on and
`billing_ui` **off** (written `!billing_ui` in the gate). With `billing_ui` on, the Billing console
uses the `billing_ui` pages and their custom `rlm*` components. With it off, the pages a build
still has get the components the platform ships: Billing Schedule Details on
`RLM_Billing_Schedule_Group`, Invoice Aging and Billing Schedule Groups Overview on the Billing tab
of `RLM_Account_Record_Page`, and Invoice Aging on `RLM_Collections_Account_Record_Page`.
Billing Schedule Groups Overview is there only for a user with one of the permissions that its rule in the
patch names: three that come with the platform's billing permission sets, and View All Data. For a user who
cannot read billing schedule groups, it never finishes loading.

The `qbrix` patch takes New Opportunity, New Case, New Lead and Share off the highlights panel of
`RLM_Asset_Record_Page`. The flag is off by default, and the base page keeps all four.

Only the `utils` patches place a component `unpackaged/post_utils` ships: no template outside them
names one, so a build with `utils` off assembles pages that need none of them
(`tests/ux/test_ux_tool.py` checks both).

**One Account page for every brand.** `RLM_Account_Record_Page` has one source, in `base/`, and the
same flags give the same page whether `quantumbit` is on or off. Nothing on it is part of a brand.
What a feature adds comes from that feature's patch:

| Flag | On the Account page |
|---|---|
| `billing` | The Generate Statement of Account action |
| `billing` on, `billing_ui` off | Invoice Aging and Billing Schedule Groups Overview, on the Billing tab |
| `payments` | The Billing tab's Payments sub-tab |
| `utils` | The QuickQuote and Reset Account actions; the Usage tab's Add Usage and View Usage sub-tabs |
| `large_stx` | The Set Up Quote action |
| `prm` and `prm_pricing` | The Partner Info section |
| `mfg_core` | The Create Service Contract Quote action |

The rest is on the page whatever the flags: platform fields, actions and components, and the New
Opportunity action from `force-app/`.

A build with `quantumbit` off gets every page the app opens: the Home, Transaction Journal and
Usage Summary pages are base pages, and only the demo setup guide on the Home page comes from the
`quantumbit` patch. `tests/ux/test_ux_tool.py` assembles the flags that change a page (`PAGE_FLAG_CHANGES` names the two cases left out), with
`quantumbit` on and off, and checks that every page an app or object names is in the output, that
every facet a page uses is defined in it, and that no patch misses its anchor.

**Tier gates**: each standalone directory and patch directory is keyed by a
*gate*, the flags that must all be true for it to be assembled. A gate mirrors
the `when:` of the `cumulusci.yml` steps that deploy the metadata the tier
references, so a page never names a field, action or page the build did not
deploy. Most gates are the tier's own flag; these mirror more than one flag:

| Tier | Gate | Deploy steps it mirrors |
|---|---|---|
| `prm_pricing` (standalone, patch, `RLM_Revenue_Cloud` app patch) | `prm and prm_pricing` | `deploy_post_prm_pricing` |
| `badger` (`RLM_Revenue_Cloud` app patch) | `badger`, and `quantumbit` and `tso` off | `deploy_post_badger`; the base app |
| `mfg_core_clm` (patch) | `mfg_core and clm` | `prepare_manufacturing` → `deploy_post_manufacturing_core`; Contract Lifecycle Management provides the component |
| `mfg_rebates` (patch, Rebates app, `Admin` profile patch) | `mfg_core and mfg_rebates` | `prepare_manufacturing` → `deploy_post_manufacturing_rebates`; the page and the access to the rebate objects ship with `mfg_core` |
| `mfg_aaf` (`RLM_Revenue_Cloud` app patch) | `mfg_core and mfg_aaf` | `prepare_manufacturing` → `deploy_post_manufacturing_aaf_forecast_set`; the access to the forecast objects ships with `mfg_core` |
| `asset_lifecycle_actions` (patch) | `quantumbit and asset_lifecycle_actions` | `prepare_quantumbit` → `deploy_post_asset_lifecycle_actions` |

The `approvals` patch is gated on its own flag, as `prepare_approvals` deploys
`unpackaged/post_approvals/`. It adds everything on the Quote page that names something from
that bundle: the submit action, the approval fields and the approval workflow component (whose
`flowApiName` is `RLM_Quote_Smart_Approval`). The base page keeps the Approvals tab with the
platform's own components.

The `docgen` patch adds only the docgen action (`Quote.RLM_Create_Proposal`).
The approval action and approval-tracking fields it once also inserted live in
`unpackaged/post_approvals/`, so they come from the `approvals` patch alone and a
docgen build without approvals references none of them.
`tests/ux/test_ux_tool.py` checks the compound gates against `cumulusci.yml`.

**Skip rule**: `EmailTemplatePage` type flexipages cannot be deployed via Metadata API
(platform restriction). During assembly, these pages are skipped, each skip is logged as a
warning, and the skipped file is recorded (with reason `non_deployable_metadata`) in
`assembly_manifest.json` so CI logs and reviewers can see that these templates were
intentionally omitted. The approval email template pages
(`RLM_Quote_Discount_Approval_Template`, `RLM_Quote_Payment_Terms_Approval_Template`) are
created at runtime by `create_approval_email_templates`.

#### YAML Patch Format

```yaml
feature: approvals          # Informational label
feature_flag: approvals     # Informational only: the gate in scripts/ux/_flags.FLEXIPAGE_PATCH_ORDER decides whether the patch applies
patches:
  - type: insert_action
    after: "CreateContract"   # Required: insert after this action value
    actions:
      - "Quote.RLM_Submit_for_Approval"

  - type: insert_action
    after: "Edit"
    actions:
      - name: "Asset.RLM_AmendAsset"          # Form with a visibility rule; every criterion must hold
        visibility:
          - field: "Record.Parent.Name"
            operator: "EQUAL"
            value: ""                         # Blank: shows when the field is blank

  - type: remove_action
    action: "Quote.RLM_Create_Proposal"  # Remove action before reinserting at new position
    ignore_missing: true                 # Don't fail if not found

  - type: add_display_field
    field: "QuoteLineItem.RLM_Approval__c"   # Adds to the displayedFields component

  - type: add_sales_txn_line_editor_field
    property: displayFields                   # Targets runtime_rca_salesTxnLineTable by default
    after: "QuoteLineItem.DiscountAmount"     # Optional; omit to append
    fields:
      - "QuoteLineItem.RLM_Distributor_Discount_Percent__c"

  - type: add_facet_field
    facet: "Quote Information"           # Section label; describes the patch only
    after: "Description"                 # Required: insert after this field in its column
    fields:
      - "RLM_Approval_Status__c"
      - name: "RLM_Payment_Terms__c"     # Only when it needs one of these two
        uiBehavior: readonly             # or required; omit for a field the user can edit
        visibility:                      # As in insert_action: all must be true
          - {field: "Record.RLM_Approval_Status__c", operator: "EQUAL", value: "Approved"}

  - type: add_component
    region: "main"
    component: "c:myLWCComponent"
    identifier: "c_myLWCComponent"
    # Optional: the component it goes right after, or right before with before_identifier.
    # Without one it comes last there. So it does when that component is not in the region yet,
    # and the assembly warns.
    after_identifier: "lst_dynamicRelatedList"
    properties:
      recordId: "{!recordId}"
      showHeader: null                   # A property with a name and no value

  - type: add_component_property              # Gives a component a list property it does not have
    component_identifier: runtime_revenue_foundation_transactionSummary
    property: footerFields
    values:
      - "Quote.Subtotal"
      - "Quote.GrandTotal"
```

A field of `add_facet_field` is a name, or a name with settings. A name alone means a field that the
user can edit and always sees, and assembles as it always did. The write-back writes the longer form
only for a field that the org gave a required or read-only setting or a visibility rule, and goes back
to the name when the org has neither any more. The write-back stops when the rule has its logic
written out (such as `1 OR 2`). A rule whose `value` is `""` or null compares with blank.
Assembly leaves `rightValue` out of such a rule, and so does a retrieve, also when an empty one was
deployed (measured on Release 264). In the `xml` of an entry an empty `<rightValue/>` is the same rule.
Assembly stops on a rule without a `value`, on a key or a setting that it does not know, and on a
`field`, `operator` or `value` that YAML does not read as text (write `"true"`, not `true`); so it
does for a button of `insert_action`. The values of `properties` and `values` are text too. An `operator` is `EQUAL` (also
when there is none), `NE`, `CONTAINS`, `GT`, `GE`, `LT` or `LE`. In `fields` a field is named without
`Record.`. When the page has the button or field already, from the template or an earlier patch, a
name alone changes nothing, and settings must be the ones it has: assembly stops on others. The
write-back gives an org's new setting to every entry that said the same as the page before.

**Patch idempotency**: An action or field that already exists (from a previous patch in the same
run, or from the base file) is not added again, nor is the list property of an
`add_component_property` patch. `add_component` and `insert_after_xml` add their content whatever
the page has.

Give each component and field in the `xml` of an `insert_after_xml` entry an `<identifier>`: assembly stops on one
without, since the write-back could not tell it from a component that someone added in the org.

#### Manufacturing parts of the pages

With `mfg_core` on, the `mfg_core` patches add the manufacturing parts to the same pages every other build
uses. There is no manufacturing copy of a page.

| Page | What is added |
|---|---|
| Account | The Create Service Contract Quote button |
| Quote | The Create Sales Agreement and Create Service Contract buttons; total cost, margin and sales agreement in the details; unit cost, total cost, margin and the covered asset in the line's side panel; cost and margin in the summary's footer; the Service Contracts related list |
| Order | The sales agreement |
| Contract | The Create Sales Agreement and New Quote buttons, the sales agreement, a Pricing Schedule tab and, with `clm` on, a Contract tab with the contract's document |
| Service Contract | The Entitlements list, through a page layout ([Layouts](#layouts)): there is no page file for it |
| Sales Agreement | A page of its own, `RLM_MFG_Sales_Agreement_Record_Page`. Its Details tab shows the page layout assigned to the user, by default the platform's Sales Agreement Layout: an org refuses field sections on a page for this object, and a dynamic related list on it shows nothing, so its lists are classic ones, which need the list on that layout too [Measured: 2026-12-26, 264, ent-mfg scratch]. That layout does not show the agreement's contract (`RLM_MFG_Contract__c`) |

**With `mfg_rebates` on too**, the platform's rebates card (`industries_mfg_rebates:rebatesCard`) is on two pages: on an
Incentives tab of the Quote page, after Approvals, and in the sidebar of the Sales Agreement page. It lists the rebates that
apply, with the quantity counted and the amount; its tab for eligible rebates is off.
[What it counts](../../unpackaged/post_manufacturing_rebates/README.md#the-rebates-card). The flag also adds the Rebates app
([below](#applications)).

**Who sees cost and margin.** Everyone who can read the fields; the page has no rule of its own.

| Fields | Read comes from |
|---|---|
| Unit cost, total cost and margin of a line (`QuoteLineItem.UnitCost`, `TotalCost`, `Margin`) | The platform's set `RevLifecycleManagementQuotePricesTaxes`, whatever the flags. The groups `RLM_Sales_Representative`, `RLM_Sales_Operations` and `RLM_PSL` contain it. It also lets the user edit unit cost and margin [Measured: 2026-12-26, 264, ent-mfg scratch] |
| Total cost and margin of the quote (`Quote.RLM_MFG_Total_Cost__c`, `RLM_MFG_Margin__c`) | `RLM_MFG_RCA`, read only. The build gives it to the build user, not to the sales representative persona |
| Planned and actual cost and margin of a sales agreement (six standard fields, on the Sales Agreement page) | The user's profile. The platform's own profiles, such as Standard User, have it; `RLM Sales Representative` does not, and no permission set here grants it [Measured: 2026-12-26, 264, ent-mfg scratch] |

So a sales representative can already read the cost of a line on any quote, and in the line editor
([cost exposure](../../skills/transaction-line-editor/references/stle-measured-behaviour.md)); this page puts it in
the side panel. Where sellers must not see cost, start with `RLM_MFG_RCA`: it carries the quote's two totals and
the unit cost of a sales agreement's product (`SalesAgreementProduct.RLM_MFG_Unit_Cost__c`, which is not on the page).
The fields of a quote's line stay readable after that. The platform's set cannot be edited, and sellers need it to
price a quote, so mute the line fields in the permission set group (not tested here), and take the `QuoteLineItem` and footer entries out of
`templates/flexipages/patches/mfg_core/RLM_Quote_Record_Page.yml`.

### Layouts

**Copy order** (last write wins for the same layout name):
1. `templates/layouts/base/` — always
2. `templates/layouts/billing/` — when `billing=true`
3. `templates/layouts/constraints/` — when `constraints=true` (overrides `OrderItem` and `QuoteLineItem`)
4. `templates/layouts/mfg_core/` — when `mfg_core=true` (adds the service contract layout)

No patching — layouts are copied as-is.

**The service contract layout** (`RLM_MFG_Service_Contract_Layout`) is the platform's own plus the Entitlements list. The
build's sales rep gets the layout without that list, because that user cannot read `Entitlement.ServiceContractId`, which
`RLM_MFG_RCA` gives and the build does not assign to the sales rep [Measured: 2026-12-27, 264, ent-badger scratch]. That user
cannot open the contracts someone else owns either: [what the sales rep cannot do](../../skills/troubleshooting/references/permissions-and-context-errors.md#the-sales-rep-cannot-activate-an-order-or-open-a-service-contract).

**Spring '26 note**: `AssetStatePeriod-RLM Asset State Period Layout` requires four new fields
(`SegmentName`, `SegmentType`, `RampIdentifier`, `SegmentIdentifier`) as of API v66.

### Applications

**Versioned selection** for `RLM_Revenue_Cloud.app-meta.xml` (highest-priority active flag wins):
- `tso=true` → `templates/applications/tso/`
- `quantumbit=true` → `templates/applications/quantumbit/`
- fallback → `templates/applications/base/`

All three name the content asset `RLM_Brand_Logo_Square` as the app logo. Every build has it: from
the bundle of the brand that is on, or with no brand on from `unpackaged/post_brand_placeholders`
([Lightning themes](../guides/lightning-themes.md#brand-images-with-neutral-names)).

The app then takes the patches in `templates/applications/patches/{feature}/`, in the order and with
the gates of `scripts/ux/_flags.APP_PATCH_ORDER`: `billing`, `payments`, `rates`, `prm_pricing`
(gated on `prm and prm_pricing`, like its Channel Program pages), `badger`, `mfg_core` and `mfg_aaf`.
All but the last two have `tso` off in their gate: the TSO template is a version of its own, which
carries the page choices of the first three itself.

The `badger` patch is a brand patch: with `badger` on and `quantumbit` off it sets
`<headerColor>` in the base app's `<brand>` to `#CC0000`. An app patch may hold bare `<actionOverrides>`
and `<tabs>` elements and one `<brand>`; each value under `<brand>` replaces the one the app has. Any other
element, or a brand value the app does not have, fails the assembly. `shouldOverrideOrgTheme` is `false` in every version
of the app, so the org's active theme decides the colors people see wherever it sets them. The Badger theme has the
same red as its brand color, and a white header background. In one full build of the `ent-badger` scenario, on the
manufacturing scratch shape, the app's header was white [Measured: 2026-12-24, 264, ent-mfg harness build].

The `mfg_core` patch adds the Sales Agreements tab after Quotes, and the Sales Agreement page, to every version of
the app. A tab goes after the app's last one, or after the one named in its `after` attribute
(`<tabs after="standard-Quote">`); naming a tab the app does not have fails the assembly. The `mfg_aaf` patch adds the Advanced Forecasts tab after Products,
also to every version. The `mfg` flag adds data only, and the assembler does not read it. Nor does it read `mfg_guidedselling`, which adds questions, scripts and product fields, and puts none of them on a page.

**Conditional standalone apps** (copied when their flag is active):
- `standard__BillingConsole` — when `billing=true` (`conditional/billing/`) or `billing_ui=true` (`conditional/billing_ui/`)
- `standard__CollectionConsole`, `RLM_Receivables_Management` — when `collections=true`
- `RLM_MFG_Rebates` — when `mfg_core=true` and `mfg_rebates=true`

An app that the UX step creates is open to no user until a profile or a permission set names it. The base `Admin`
and `RLM Sales Representative` profiles name `RLM_Revenue_Cloud`; each conditional app of ours has an
`add_app_visibility` entry for the `Admin` profile (see [Profiles](#profiles)). A permission set cannot do it earlier in the build: the app is not there before step 31.
`RLM_Receivables_Management` (label Billing - Receivables Management) is open to System Administrators only; assign
it to others in Setup.

`RLM_MFG_Rebates` (label Rebates) is a console app with eight tabs, all of standard objects: Rebate Programs, Accounts,
Opportunities, Quotes, Sales Agreements, Orders, Rebate Claims and Transaction Journals. Accounts, opportunities, quotes,
sales agreements and orders open on the same pages as in the Revenue Cloud app: the app names the Account, Opportunity and
Sales Agreement pages itself, and the Quote and Order pages come from the object. A transaction journal opens on the platform's
page, not on `RLM_Transaction_Journal_Record_Page`: that one is for the ledger and usage, and leaves out the product and the
rebate payouts. The `mfg_rebates` patch of the `Admin` profile opens the app to System Administrators. For other
users, assign the app in Setup or in a permission set; they also need access to the
[rebate objects](../references/revenue-cloud-permissions.md#manufacturing-psg-set-mfg_core_groups----mfg_core-true).

A conditional app then takes the navigation patches of `scripts/ux/_flags.CONDITIONAL_APP_PATCH_ORDER`
whose gate is on: `templates/applications/patches/{feature}/{app}.patch.xml`, holding bare `<tabs>` and
console `<mappings>` elements (anything else fails the assembly). A tab is added as in the Revenue Cloud app
and a mapping in tab-name order; entries already there are skipped. `billing_ui` adds the
Collections Dashboard tab (shipped in `unpackaged/post_billing_ui`) to `standard__CollectionConsole`,
so the tab is named only in a build that has both `collections` and `billing_ui`.

The tab itself deploys with `deploy_post_billing_ui` (`prepare_billing`, step 16), before the UX step
(31) in `prepare_rlm_org`. On an existing org, deploy the `billing_ui` bundle before running
`assemble_and_deploy_ux` with `billing_ui` on, as most `billing_ui` pages already require (7 of the 9
place components from that bundle): an app naming a tab the org does not have fails to deploy.

### Profiles

**Strip-and-build approach**:
- Early-stage profiles in `force-app/main/default/profiles/` and `unpackaged/post_*/profiles/`
  are **stripped** of `layoutAssignment` and `applicationVisibilities` elements. They deploy
  at step 5 with only `classAccesses` (and other non-personalization grants).
- At step 31, `_assemble_profiles` reads the **base template** (full layout assignments, tabs +
  app visibility) from `templates/profiles/base/` and applies feature patches.
  `RLM Sales Representative` is assembled only when `personas=true`
  (`_flags.PERSONAS_PROFILES`); the other two base profiles always are.

| Patch file | Activates when | Effect |
|---|---|---|
| `patches/billing/Admin.yml` | `billing=true` | Adds `GeneralLedgerAccount`, `InvoiceLine`, `UsageResource` layout assignments; turns on the Credit Memos, Invoices, Legal Entities and Payments tabs |
| `patches/constraints/Admin.yml` | `constraints=true` | No-op (layout names unchanged; only content differs) |
| `patches/prm/RLM Custom Partner Community User.yml` | `prm=true` | Adds 12 PRM object layout assignments |
| `patches/collections/Admin.yml` | `collections=true` | Opens the `RLM_Receivables_Management` app to administrators |
| `patches/mfg_core/Admin.yml`, `patches/mfg_core/RLM Sales Representative.yml` | `mfg_core=true` | Assign the service contract layout |
| `patches/mfg_rebates/Admin.yml` | `mfg_core=true` and `mfg_rebates=true` | Opens the `RLM_MFG_Rebates` app to administrators |

The base `Admin` profile turns on the Assets tab, and the billing patch four more. An Enterprise org has Assets, Credit
Memos, Legal Entities and Payments on already; a Developer org has them off for administrators. Both have Invoices off.
A tab that is off does not show in an app that lists it.

### Compact Layouts and List Views (`objects`)

Simple feature-conditional copy from `templates/objects/{feature}/` into
`post_ux/objects/{ObjectName}/{subtype}/`. No patching.

Copy order: `base` (always) → `billing` → `tso` → `collections` (there is no `templates/objects/tso/` today, so that tier adds nothing)

> **Collections note**: The `RLM_All_Collection_Plans` list view lives at
> `templates/objects/collections/CollectionPlan/listViews/` and targets the **native
> `CollectionPlan`** object (verified: standard object, fields `Name`/`Status`/`DaysPastDue`/
> `AccountId`/`OwnerId`). The earlier `CollectionPlan__c` directory name was incorrect and has
> been corrected. (The stale homegrown `Collection_Plan_Activity__c` object — never used in
> any current org — was removed entirely; collections uses native platform objects.)

---

## CCI Task Reference

### `assemble_and_deploy_ux`

```
cci task run assemble_and_deploy_ux [options]
```

| Option | Default | Description |
|--------|---------|-------------|
| `-o metadata_type` | `all` | `all`, `flexipages`, `layouts`, `applications`, `profiles`, `objects` |
| `-o metadata_name` | (none) | Full source filename to generate one item, e.g. `RLM_Quote_Record_Page.flexipage-meta.xml`. Type is inferred from suffix. |
| `-o deploy` | `true` | Set `false` to assemble without deploying (inspect `unpackaged/post_ux/` output) |
| `-o output_path` | `unpackaged/post_ux` | Override output directory |

**Examples:**

```bash
# Assemble and deploy everything (production use via prepare_ux flow)
cci task run assemble_and_deploy_ux --org beta

# Dry-run: assemble only, no deploy (local — no org needed)
cci task run assemble_and_deploy_ux -o deploy false

# Regenerate a single flexipage
cci task run assemble_and_deploy_ux --org beta \
    -o metadata_name RLM_Quote_Record_Page.flexipage-meta.xml

# Regenerate and inspect a profile without deploying (local; no org needed)
cci task run assemble_and_deploy_ux \
    -o metadata_name Admin.profile-meta.xml \
    -o deploy false

# Assemble only layouts (local; no org needed)
cci task run assemble_and_deploy_ux \
    -o metadata_type layouts -o deploy false
```

### `prepare_ux` flow

```bash
cci flow run prepare_ux --org dev-sb0
```

Two-step flow: runs `assemble_and_deploy_ux` (full assembly + deploy) then
`reorder_app_launcher`. Runs as step 31 of `prepare_rlm_org` when `ux=true`.

---

## Drift Capture and Writeback

When UX changes are made directly in the org (e.g. rearranging components on a
Lightning page), the templates need to be updated to match. The drift capture and
writeback workflow automates this. It runs without CCI through
`scripts/ux/ux_tool.py` and addresses the org by its **sf CLI** alias or username
(`--target-org`), never a CCI alias. Full option reference: `scripts/ux/README.md`.

These commands take their feature flags from
`unpackaged/post_ux/assembly_manifest.json`, the record of the last assembly, so
they compare against what was assembled and deployed rather than the
`cumulusci.yml` defaults (which they fall back to when no manifest exists).
`--flag name=value` overrides a recorded value.

### Workflow

```
1. capture-drift  — retrieve org state, diff against templates
2. (review drift_report.json)
3. apply-drift    — writeback to templates, diff against the org state, re-assemble
```

### `capture-drift`

```bash
python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias>
```

Steps:
1. `retrieve` — retrieves live flexipages from the org into `unpackaged/post_ux/`
2. `diff` — compares retrieved state against assembled output, writes `drift_report.json`

Add `--fail-on-drift` to exit 1 when any page differs.

### `apply-drift`

```bash
python scripts/ux/ux_tool.py apply-drift
```

Needs no org: it works from the state `capture-drift` left in `unpackaged/post_ux/`.

Steps:
1. `writeback --apply` — reverse-applies patches to compute new base templates
   (flexipages only: `capture-drift` retrieves no layouts)
2. `diff` — compares the updated templates against the org state still in
   `unpackaged/post_ux/` and reports any drift writeback could not resolve
   (with `--fail-on-drift`, exit 1)
3. `assemble` (no deploy) — re-assembles `unpackaged/post_ux/` from the updated templates

The diff runs before re-assembly because assembly overwrites the org state.

### `writeback`

```bash
# Dry-run (default) — shows what would change without modifying templates
python scripts/ux/ux_tool.py writeback

# Execute writeback
python scripts/ux/ux_tool.py writeback --apply

# Single page
python scripts/ux/ux_tool.py writeback \
    --name RLM_Order_Record_Page.flexipage-meta.xml --apply
```

| Option | Default | Description |
|--------|---------|-------------|
| `--apply` | off (dry run) | Actually write back templates |
| `--name` | (none) | Process a single flexipage |

Writeback handles flexipages only (`retrieve` fetches no layouts) and keeps no
backup copies: review the result with `git diff templates/` and revert with git.

### Writeback Algorithm

The assembler invariant is: `base + patches = deployed state`.
Writeback computes: `new_base = org_state - reverse(patches)`.

For each flexipage with active patches, in memory:
1. Parse the org's page from `unpackaged/post_ux/`
2. Take each patch off again, the last one first (inserted actions, fields, components,
   and `insert_after_xml` content). What is left is the new base template
3. Read each patch's content again from the org's page as it was with that patch and none of
   the later ones
4. Prove the result: the new template with the new patches must give back the org's page, item for
   item and in the same order. If a patch puts its content in another place than the org has it, the
   patch gets the neighbor it now stands beside
5. Check that no item, button or column changed its owner: from the template to a patch, from a patch to the
   template, or from one feature's patch to another's

Only when every page has passed are the files written, all together. An error while writing puts
back the ones already written. A dry run does everything but the writing, so it stops where the real
one would.

For standalone flexipages (no patches): copy org file directly to the standalone
template directory.


Profile writeback is not automated — profile changes require manual review and
are applied with oversight.

### Patch YAML Auto-Update

During writeback, the task also updates YAML patch files to reflect the current
org state. The content of an `insert_after_xml` patch is looked up by name (regions) or
identifier (components and fields), wherever the org has it. Its anchor moves to the region or
item before it when the old one no longer fits. The same goes for the `after`, `after_identifier` and
`before_identifier` keys of the other types: when the Account page's Payments sub-tab is dragged
before Invoices, its entry gets `before_identifier: flexipage_tab5`. The new neighbor of a tab,
section, component or field is always one that every build with the patch has: the template's, or one
that an earlier entry of the same feature, or of one that this one needs (`mfg_core` for `mfg_core_clm`), adds in each such build.
A button or column can come to name another feature's, when nothing else is in its list. Patches
whose content no longer exists in the org are removed from the YAML file.

An entry that assembly could not place, because the neighbor or component it names is gone, was never
on the page, so the org did not remove it. The write-back keeps it as it is and names it in a warning.
Delete the entry, or, once the org's edits are written back, correct it, reassemble and deploy, and
only then retrieve and write back again. The order matters: with a neighbor that is there, assembly
places the entry, and until the org has its content, a write-back takes it for removed and drops the
entry without a warning. If the org has the content (someone added it by hand, or the org is older
than the change), the entry gets the place it has there, and a field or button its settings and rule.
A warning names each entry that the org changed this way, and which of its keys: check that it is the list or
section you want, and that no rule or setting is lost.
A `remove_action` entry goes when the org has the button, and an entry for a property that the
template has already goes when the org removed that property.

If the template lost the region an anchor names while the patch's flag was off,
the assembler warns and puts the patch's regions after the last one. If the tab set
that shows them is gone too, they are on the page and nothing shows them. The write-back names
each patch whose flag is off and that no longer fits the page, because its anchor is gone or in a
list of another kind of component, or because it would add a component or a rule a second time. It leaves the patch as it is: edit the entry.

The write-back stops, and changes nothing, when an edit would mix the
content of two features, or when a patch has no place for the edit. The log names the
patch and the item. The usual causes:

- a component that an `add_component` patch adds was moved to another tab or section,
  given a new identifier, or given a visibility rule. A rule can be an entry of its own: an
  `insert_after_xml` entry after the component's `<identifier>`, below the entry that adds the
  component. The write-back keeps such an entry, and drops it when the org took the rule off
- a tab, section or column would become part of the template or of one patch, and the region it shows
  part of another: a build would have the one without the other. A copy of a patched tab that shows
  the same region does that. So does a new tab to which the org gave the identifier of a deleted one
  that a patch adds: delete the entry of the old one, and the new one goes into the template
- a visibility rule that a patch gives a component with such an entry was edited, or the component
  was given a new identifier. Two components of the templates have one: the settlement card on the
  Account page (`billing`) and the Path on the Quote page (`personas`). Edit the rule in the patch.
  When the org removed the component, the write-back goes on: the component leaves the template and
  its rule leaves the patch
- a component or field was moved out of a region that a patch adds
- something already on the page was moved into a tab or section that a patch adds
- the button that an `insert_action` patch names is in a second list, which comes first in the file:
  assembly would put the buttons of the patch there. A new related list with an "Edit" button does that
- a button or column that a patch adds to a list by its name, or a custom field in any list of a
  patch, was moved or copied to a list of the template or of another feature's patch. If you do want
  it in the template, add it to a list there by hand and run the write-back again. Every other button
  or column can go into any list: the template's own ("Edit"), and the buttons and standard columns
  of a related list that a patch adds as a whole ("Status")
- something with regions of its own (tabs, an accordion, a field section, a column) was
  put into such a tab or section
- the items of one `insert_after_xml` entry no longer stand together: on the Order page, one of
  the billing tabs was moved away from the others, or another tab was put between them
- the fields of one `add_facet_field` entry no longer stand together, or something other than a
  field, or a second copy of one, is right before them
- the item right before a patched one is now another feature's, which a build can lack. That can
  happen when the template's item between the two was deleted. If you always build with both
  features, name that item in the entry yourself, and run the write-back again. A component
  of an `add_component` entry can go before the next item instead, if that is not another feature's,
  or last in its region
- a field that a patch adds, or the items of an `insert_after_xml` entry, now come first in their
  column, tab or section: such an entry can only name what comes before
- a field that a patch adds got a visibility rule with a logic of its own (`1 OR 2`): a patch holds
  only criteria that must all be true. The same goes for a button of an `insert_action` patch
- a field that a patch adds is on the page a second time
- the page has two regions of one name, and a patch adds one of them
- an entry that assembly could not place fits again, because the org has the neighbor it names, or the
  org has only a part of what it adds. The next build would show what this org does not. Take what the
  org lacks out of the entry (delete the entry when nothing else is in it) and run the write-back
  again. To keep what you took out, then put it back, into the entry as the write-back left it or into
  a new one, with a neighbor that is there. Reassemble with the org's flags and deploy, and only then
  retrieve and write back again. A deploy before the org's edits are written back undoes them, on
  every page it sends
- the org has a new component of the kind that an entry adds which assembly could not place, under
  another identifier. If it is the entry's own, added by hand, give the entry that identifier and, for
  `add_component`, its region; such an entry then gets the properties that the component has in the
  org. If not, the org lacks the entry's: go on as in the point before this one
- the org has the list of an `add_component_property` entry that assembly could not place on another
  component. If someone built it again there, give the entry that `component_identifier`, unless the
  component has the property in the template: the message then says to delete the entry. If not,
  delete the entry, or do as above to keep it
- an `add_component_property` entry names a component that has the property in the template, and the
  template would be saved with another value for it, once what the other entries add is taken off.
  The template's property is the one a build has. If that value belongs in the template, delete the entry and run the write-back again
- the org has another component, or other content, under the identifier of such an entry. Give the
  entry the org's content and, for `add_component`, its region, or do as above and put it back under
  another identifier
- the org has a button of such an entry on a list that did not have it, and other lists have one of
  that name (`New`), or the entry's neighbor is on another list. Delete the entry and run the
  write-back again: the org's button goes into the template, with its rule, and so into every build.
  Then put the entry back as above. If the org's button is to be the entry's, move it by hand from the
  template into the entry at that time, with its rule as `visibility`: without that, everyone would
  see it. A button whose rule has a logic of its own (`1 OR 2`) stays in the template. An entry needs
  a button to name that no list before it on the page has, so on a related list that has only `New` it
  stays in the template

For example, the Incentives tab of the Quote page (`mfg_rebates`) names the Approvals tab before
it. Dragging either one, putting another tab between them, or giving one a new title is written
back. The write-back stops when the Incentives tab gets a new identifier or a visibility rule.

When the write-back stops, edit the patch file by hand, or write back the other pages one
at a time with `writeback --name <file> --apply`. When the log names several patches of one
page, start with the first: the others can be a result of it.

After each write-back, read the diff of `templates/`. What it cannot decide for you:

- The order of the buttons or columns in a list, when a patch adds some of them. They are all on
  the page, and those of a patch stand together, right after the one it names. The write-back names
  the component whose order it did not keep, and `apply-drift` reports the page as drifted (exit 0
  without `--fail-on-drift`). To keep the org's order, edit the entry by hand. A deploy without that
  gives the org the order of the patch.
- The order of the regions in the file, and the identifier of a field that a patch adds, do not show
  on the page. They are reported as drift and not written back.
- An item from the template, or from a region that a patch adds, that was deleted and
  added again counts as a new one. It is written where it now is: into the template, or
  into the patch whose tab or section holds it.
- A copy of a patched component, under an identifier of its own, is the org's new component: it goes
  into the template, with any list the patch gave the first one. A build without the feature then
  has it too. A copied tab or section that shows a region of the patch, or a copy with a custom field
  of the patch in a list, stops the write-back instead.
- A component or field without an `<identifier>` is not refused when its `insert_after_xml` entry
  uses a prefix, such as `xsi:`, that the entry's `xml` does not declare.
- The message for a missing `<identifier>` names the patch's entry also when the item without one
  came from the org.
- The required or read-only setting of a field is written back as the org has it, in the template
  and in a patch. A deploy can change it: the platform makes a field that the
  object requires, or that nobody can edit, required or read-only on the page. Check that the others are meant.
- An entry can move to another list: when a button of an entry that assembly could not place is only
  on a related list in the org, the entry gets its place there, with a warning. (The write-back stops
  when that list has no button to name that no list before it has: delete the entry, write back, and
  put it back.) A build without the feature lacks the button on that list.
- When someone builds the list of an `add_component_property` entry that assembly could not place again
  by hand on another component, with more or fewer values, that list goes into the template and the
  entry stays. The write-back stops when the values are the same, or when a custom field of the entry
  is one of them.
- The stop for the same values does not apply when the entry's component has another list for that
  property, or when another entry for that property names the component with the list.
- After you restore an entry, or edit one once the org's edits are written back, reassemble and
  deploy, and only then retrieve and write back again: until then a write-back takes the difference
  for an edit made in the org, and drops what you added. A warning about an anchor or a neighbor means
  that the entry's content is not on the page, or that it comes last: give the entry a new one, or,
  for a component that is to come last, none.

### XML Serialization

The assembler preserves `&quot;` entity encoding in `<value>` elements that
contain HTML (`&lt;`) or JSON (`[{`, `{"`). For unpatched flexipages (no active
patches), the assembler bypasses ElementTree entirely and uses a direct file
copy to avoid any serialization artifacts.

---

## Output: `unpackaged/post_ux/`

This directory is **git-tracked** by design. Committing the assembled output:
- Makes UX changes reviewable in PRs
- Allows debugging discrepancies between expected and actual assembly
- Provides a reproducible artifact for org comparison

The directory is fully regenerated on every task run (all type subdirectories are cleaned
before assembly). Do not hand-edit files here; edit the templates instead.

```
unpackaged/post_ux/
├── assembly_manifest.json     # Assembly run metadata: timestamp, flags, all items
├── drift_report.json          # Drift analysis output (git-ignored)
├── flexipages/                # assembled flexipages (61 in the committed output; EmailTemplatePage types excluded)
├── layouts/                   # assembled layouts (21 committed: 18 base + 3 billing; constraints overrides replace two base files)
├── applications/              # RLM_Revenue_Cloud plus the conditional apps for active flags
├── objects/                   # object UX bindings, compactLayouts + listViews organized by object
└── profiles/                  # assembled profiles (3 in the committed output; RLM Sales Representative assembles only when personas=true, so 2 otherwise)
```

### assembly_manifest.json

Written on every run. Contains:
- `assembled_at`: ISO 8601 UTC timestamp
- `feature_flags`: snapshot of all custom project flags at assembly time
- `assembled`: list of all items with `type`, `name`, `dest`, `source`/`patches`

---

## `.forceignore` Entries

`.forceignore` keeps the UX metadata that moved to `templates/` out of the early deploys
(`deploy_full`, `deploy_pre` and the feature `deploy_post_*` tasks), so that metadata
reaches an org only through `prepare_ux`. Read the file itself for the authoritative list.
In summary it excludes:

- `force-app/main/default/flexipages` and `force-app/main/default/layouts`
- the object-meta bindings for Asset, Contract, Quote, Order, OrderItem, QuoteLineItem and
  FulfillmentOrderLineItem, and the Asset, Contract and Quote compact layouts and the
  Asset and Product2 list views, all now under `templates/objects/base/` (the Account, Contact,
  Contract and Order list views there are not `.forceignore` entries)

Separately, `.forceignore` also lists the two `EmailTemplatePage` approval flexipages in
`unpackaged/post_approvals/flexipages/`. Those are never deployed by any path (a platform
restriction; see below).

The earlier per-feature `unpackaged/post_*/flexipages|layouts|applications` exclusions no
longer apply: those directories were removed when their content moved to `templates/`.

---

## Known Limitations and TODOs

### EmailTemplatePage flexipages

`RLM_Quote_Discount_Approval_Template` and `RLM_Quote_Payment_Terms_Approval_Template` are
`EmailTemplatePage` type and **cannot be deployed via Metadata API**. The assembly task
detects this type and skips them with a logged warning. These pages are created at runtime by
`create_approval_email_templates` via the REST API.

### Collections objects path

`RLM_All_Collection_Plans.listView-meta.xml` now lives at
`templates/objects/collections/CollectionPlan/listViews/` and targets the **native
`CollectionPlan`** object (object API name verified against a live org). The list view is
assembled into `post_ux/objects/CollectionPlan/listViews/` only when `collections=true`.

### tso=true pages not checked one by one

The `RLM_Revenue_Cloud` TSO application variant and the two `tso` flexipage patches
(`RLM_Billing_Home_Page`, `RLM_Collections_Account_Record_Page`) live in `templates/`.
A full build with `tso` on (harness profile `cdo-template`, which deploys them at step 31)
passed on 264 on 2026-12-23. The page checks in Phase 3 below have no recorded result.

---

## Test Plan

### Phase 1 — Baseline (tso=false) ✅ Completed

*Results below were recorded when the phase ran; they were not re-measured on 2026-11-26, and the item counts predate later template changes.*

| Test | Org | Result |
|------|-----|--------|
| `assemble_and_deploy_ux -o deploy false` (dry run, all types) | dev-sb0 | 71 items assembled; EmailTemplatePage pages correctly skipped |
| `assemble_and_deploy_ux` (full deploy) | dev-sb0 | 69 components deployed; `status=Succeeded` |
| Single-item generation: `RLM_Quote_Record_Page.flexipage-meta.xml` | dev-sb0 | 14 patches applied |
| PRM profile patches (12 layout assignments) | dev-sb0 | Confirmed via assembly log |

**Active flags during Phase 1:**
`qb, billing, tax, rating, rates, clm, dro, prm, docgen, payments, constraints, analytics, procedureplans`

---

### Phase 2 — ux=false gate test

Verify that setting `ux=false` completely skips `prepare_ux` with no side effects:

1. Set `ux: false` under `project: custom:` in `cumulusci.yml` or, for a harness build, in the scenario's
   `flag_overrides` (a `prepare_ux` you run yourself reads only `cumulusci.yml`)
2. Run `prepare_rlm_org` (or just `prepare_ux` directly)
3. **Expected**: `prepare_ux` step is skipped; no UX metadata deployed; org functional
4. Confirm `unpackaged/post_ux/` is unchanged after the run

---

### Phase 3 — tso=true test (build passed, page checks not recorded)

TSO introduces:
- `RLM_Revenue_Cloud.app-meta.xml` from `templates/applications/tso/` (different tab set,
  custom branding)
- 2 TSO flexipage patches from `templates/flexipages/patches/tso/` (the Billing Cases
  components on `RLM_Billing_Home_Page` and the `RLM_Collections_Account_Record_Page`
  Disputes tab), applied on top of the `billing_ui` page and the `collections` page
- TSO-specific profile app visibility differences
- App Launcher ordering handled dynamically by `reorder_app_launcher` (no static appMenu)

**Test steps:**

1. Build the template org with the harness scenario `cdo-template`, or set `tso: true` under
   `project: custom:` in `cumulusci.yml`. The scenario's flag applies only inside the harness run, so for
   step 2 set it in your `cumulusci.yml` either way, and don't commit it
2. Run dry-run to inspect output:
   ```bash
   cci task run assemble_and_deploy_ux -o deploy false        # dry-run: local only, no org needed
   ```
3. Verify:
   - `unpackaged/post_ux/applications/RLM_Revenue_Cloud.app-meta.xml` comes from
     `templates/applications/tso/` (not quantumbit variant)
   - The `tso` patches appear in the `patches` list of `RLM_Billing_Home_Page` and
     `RLM_Collections_Account_Record_Page` in `assembly_manifest.json` (the
     first also needs the `billing_ui` flag and the second the `collections` flag, whose tiers ship those pages)
   - Assembly manifest shows `tso: true` in `feature_flags`
4. Deploy and verify in the org UI:
   - TSO-specific Lightning pages load without component errors
   - All record pages function correctly with TSO field/component additions

**TSO flexipages to validate** (needs a live TSO-shaped org, where the extended Dispute
object with `InvoiceId`/`CaseId` exists): confirm the Billing Cases cards render on the
Billing home page and the Disputes tab of the Collections account page without
`ApiQueryException`. The patch files state this rationale in their headers.

---

### Phase 4 — Full `prepare_rlm_org` regression

After Phases 2 and 3 pass independently:

1. Build a fresh org end-to-end with the [build harness](../guides/build-harness.md#before-the-first-build),
   which records each step and can `resume` a failed build:
   `python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs`.
   The org lasts one day unless you raise `days`.
   (Plain CumulusCI, which can't resume: `cci flow run prepare_rlm_org --org <fresh-org>`.)
2. Confirm all UX deploys succeed at step 31
3. Spot-check record pages in the org UI:
   - Quote Record Page: all actions present in correct order
   - Profile layout assignments: Admin profile can open all expected record pages
   - PRM profile: Partner Community User can access PRM objects
4. Run `cci task run assemble_and_deploy_ux` a second time (idempotency check): should
   succeed with same deployed count

---

## Debugging

### Inspect the assembled output before deploying

```bash
cci task run assemble_and_deploy_ux -o deploy false        # local only, no org needed
```
Review `unpackaged/post_ux/` and `unpackaged/post_ux/assembly_manifest.json`.

### Regenerate a single item

```bash
# Single flexipage (also deploys it)
cci task run assemble_and_deploy_ux --org beta \
    -o metadata_name RLM_Quote_Record_Page.flexipage-meta.xml

# Single layout, no deploy (local; no org needed)
cci task run assemble_and_deploy_ux \
    -o metadata_name "Quote-RLM Quote Layout.layout-meta.xml" \
    -o deploy false
```

### Check what feature flags were active for a past assembly

```bash
cat unpackaged/post_ux/assembly_manifest.json | python3 -m json.tool | grep -A 20 '"feature_flags"'
```

### Source tracking conflicts

If `sf project deploy start` fails with `SourceConflictError`, clear the local tracking:
```bash
# Find the org ID
sf org display --target-org <alias> --json | python3 -c "import sys,json; print(json.loads(sys.stdin.read())['result']['id'])"
# Delete tracking index
rm -rf .sf/orgs/<org-id>/localSourceTracking
```

### Capture and apply org drift

```bash
# Step 1: Capture drift (retrieve + diff); sf CLI alias, not a CCI alias
python scripts/ux/ux_tool.py capture-drift --target-org <sf_alias>

# Step 2: Review the drift report
cat unpackaged/post_ux/drift_report.json | python3 -m json.tool

# Step 3: Apply drift to templates (writeback, diff against the org state, reassemble)
python scripts/ux/ux_tool.py apply-drift --fail-on-drift

# Step 4: Check the result
# Exit 0 means the updated templates reproduce the org state; exit 1 means some
# drift remains — see unpackaged/post_ux/drift_report.json.
```

### Adding a new patch type or flexipage

1. Add or edit the YAML patch file in `templates/flexipages/patches/{feature}/`
2. Run `cci task run assemble_and_deploy_ux -o metadata_name <pagename>.flexipage-meta.xml -o deploy false` (dry-run; local, no org)
3. Inspect the output file and compare to the page it patches in `templates/flexipages/base/` or the matching `standalone/` tier
4. When satisfied, run without `-o deploy false` to deploy

A new patch **type** is one `PatchOp` entry in `FLEXIPAGE_OPS`
(`scripts/ux/_patch_ops.py`): its apply, reverse, describe and refresh functions.
Assembly, writeback and the patch-file refresh all dispatch through that table. A type
that adds items also needs a line in `patch_items` in the same file, so that writeback
sees when the org moved one into another patch's tab or section, or into the template. One that
puts items at a place also needs a `place` function: it names the neighbor that the items have
in the org. Without it, the write-back stops when the org moved them.
